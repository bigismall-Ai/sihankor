#!/usr/bin/env python3
"""核签（signoff）——按政策件给模型书变更集定档、备签、自动签与台账红线。

用法：
    python3 py/signoff.py check    # 政策自洽＋夹具负正测＋签核台账与包仓六红线
    python3 py/signoff.py sign <packet_hash> --by <签名人> --reason <理由>
                                  [--neighbor "<fid>:distinct:<why>" | --neighbor "<fid>:withdraw"
                                   | --neighbor "<fid>:escalate"]…
                                  # D1 收签流：人签一个 packet 档签核包（RUL preflight-screws §三）；
                                  # 近邻前 hot_topk 名（政策 [neighbors]）逐条须带处置，缺任一即
                                  # 拒签（RUL probe-layers §三／probe-trigger-relative）；清单内
                                  # 热集外的条目可自愿处置，另落 neighbor_disposition 一行
    python3 py/signoff.py reject <packet_hash> --by <签名人> --reason <理由>
                                  # 驳包：同样落台账（一包一决；驳包不带处置）
    python3 py/signoff.py retract <ev:行指纹 | packet_hash> --by <签发人> --reason <撤因>
                                  # 撤一条台账事件（tombstone）：追加 signoff_retracted 一行，
                                  # 引用被撤行的行指纹＋该行 kind 与 packet_hash＋撤因＋签发人；
                                  # 不删任何既有行（append-only 不破）。被撤行仍在账可追查，
                                  # 但不再计入台账红线与热集对表；其「一包一决」资格同步失效
                                  # （撤后重签合法）——误事件的正路，不手工删行
    python3 py/signoff.py asset <声明 id>
                                  # 批 87 资产面：读 core/law/assets.toml → 校验 path 里
                                  # pointer 的现值 == 声明值 → 产 assert:<id> 包进包仓；
                                  # 签名仍走 sign <packet_hash>（kind=human_signed）
退出码：0＝全绿/已落账；1＝有红/拒签；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

判据全部住政策件 core/law/signoff-policy.toml（数据），代码只求值：
  - 分级判据（机械信号词表＋每档 all_absent／any_present，first-match）
    与处置（auto／packet／ruling）从政策件读入，代码不写死规则；
  - 签核包六件套字段闭集（RUL signoff-packet 五件＋RUL probe-layers 近邻节）：
    变更清单／波及闭包／查重比对／人话 lint／RT 四检／近邻节（L4/L5 合并去重，
    经 py/probe.py 五层漏斗现算）——[packet] 段（sections／fields／digest_keys／store）
    与代码双面绑，恰等才肯载；intake --write 落盘成功自动产包进包仓；
  - 近邻处置事务（RUL probe-layers §三）：[neighbors] 段（topk／hot_topk／floor_sim／actions／
    structural_words）住政策件；签包时近邻由机器现算注入（build_packet 算好、签名时重算
    对表——热集对不上即拒签，防提案方塞假近邻清单）；处置三值 distinct／withdraw／escalate；
    热集＝每条公式近邻前 hot_topk 名（相对口径，与相似度器分数尺度解耦；第一名低于
    floor_sim 即热集空——RUL probe-trigger-relative）；自愿处置只许引用机器清单内条目，
    签后另落 neighbor_disposition 过程事件；
  - 验单两侧口径（同一公式两侧取面，不自创新概念）：机器清单＝包内记录∪现算。
    签时（注入防线）必处置面＝包内记录热集∪现算热集、自愿清单＝包内记录清单∪
    现算点名单（含提名）——拒签带待补清单（pending：fid＋出处），补齐即重签
    （机器全量重验，免人工重推）；审计回放（红线六）覆盖按包内冻结热集、自愿
    只认包内记录清单（语料增长不追签，后来者如实记注）。离线包＋同批连签时
    现算面含兄弟式而包内记录不含——两侧差集的正路＝撤单（signoff_retracted）：
    自愿行撤后不再计数，不手工删行；
  - 撤单（signoff_retracted，误事件闭集修正·tombstone 形）：被撤行不再计入红线
    一/二/三/五/六与热集对表（prev 物理链照验——行仍在链上）；红线四按未撤事件
    算已决（被撤的 human_signed 不再算包已决，撤后重签合法）。撤单引用不存在的行、
    重复撤同一行、撤单撤撤单、target 对不上被撤行 → 红；机械上不区分撤「未提交
    自误」与「已提交治理动作」——权限在签发人纪律；
  - 政策件版本＝全文哈希（机器派生，不写字面量，照公理册规矩）；修订链 [[superseded]]
    冻结历史口径——老版本签的事件与包按其签发时闭集验，不回溯追改（RUL probe-layers §五）；
  - 词表闭集双面绑：政策件声明的信号／变更种类与代码可产的集合必须恰等，
    对不上即拒载——改判据必须换政策，换政策必须再走裁定。

函数面：
  classify(before, after)     纯函数：两份快照 → 档位＋处置＋信号＋变更清单
  build_packet(...)           纯函数：签核包六件套——变更清单、波及闭包（tide_poc.affect
                             正向消费者闭包）、查重比对（canon／canon_free 双规范形）、
                             人话 lint 逐条（gloss_lint 三前哨）、RT 四检（rt_check 四检面）、
                             近邻节（probe 五层漏斗 L4/L5 合并 topk，带相似度器铭牌）；
                             六摘要进 basis，packet_hash 绑事件体、content_hash 绑全包
  write_packet_file(packet)   落包仓（intake --write 自动调）
  check_packet_file(doc)      红线三·包面四查：字段闭集（按包内政策版本选表）／六摘要重算／
                             双哈希重算
  sign_d0(before, after)      档位处置＝auto（现行 D0）且政策在场 → 向
                             core/law/signoffs.ndjson 追加 auto_signed 事件
  sign_packet(...)            人签事务：包内近邻热集重算对表＋处置三值判定 →
                             human_signed（处置全文进事件）／signoff_blocked_neighbor
                             （withdraw 中断留痕）／neighbor_escalated（包转待人裁）
  check()                     扫台账与包仓执行六红线（含红线六·审计回放）

六红线（前五道沿革见 RUL signoff-d0/signoff-packet/preflight-screws §三；红线六＝RUL probe-layers §四）：
  一、无政策引用（缺 id／缺版本）或政策版本既非现版也不在 [[superseded]] 修订链 → 红；
  二、非 auto 档（按政策件求值，现行＝D0 之外全档）出现 auto_signed，
      或事件内变更种类越出所签档政策容许的种类 → 红；
  三、packet_hash 查重（裁决事件面：human_signed／signoff_rejected；过程事件不进判重）、
      （auto_signed）与事件体字段重算不符（事件被改）、prev 链（签前账本头）断 → 红；
      包仓逐包四查——篡改包内任一字段（六件任一件、身份对比表、basis、字段闭集）
      重算必不符 → 红；
  四、packet 档（现行 D1）包无签/驳/escalate 事件且非本批新建（git HEAD 已收录）→ 红
      （neighbor_escalated＝待人裁，豁免不红、stats 报数）；
  五、签/驳事件引用的 packet_hash 不在包仓（指空）或事件体不合人签 schema → 红；
  六、审计回放：已签事件（带近邻处置者）与**当前**重算的近邻清单对表——sim 仍超阈而无处置、
      处置理由为空/纯空话、distinct 而今 L1/L2 现判重（后来真重了）、相似度器铭牌换装
      未复审 → 红（负例三型夹具自证）。验单面＝包内冻结热集∪撤单生效集：被撤行
      （signoff_retracted 引用）不再计入对表与各红线。

sign <packet_hash>（RUL preflight-screws §三＋probe-layers §三）：D1 档包产出后的「人签」动作——
  落 human_signed 事件（带 policy 引用与 prev 链，无时间戳无随机）；reject 同理落
  signoff_rejected（理由必填）；一包一决。近邻处置事务：包内近邻 sim ≥ 阈值者逐条须带
  --neighbor 处置——distinct（why 必填非空且过地板检查：含符号表内符号名、词册词条或
  政策 structural_words 结构词之一）→ 处置全文进 human_signed；withdraw → 事务中断，
  落 signoff_blocked_neighbor 提示先撤草稿；escalate → 落 neighbor_escalated 包转待人裁。

事件与包均无时间戳、无随机：同一变更集在相同政策与相同账本头下重放，字节确定。
限度（RUL signoff-d0 §四）：台账自查可证范围＝事件自洽性＋政策对表，
格式全对却凭空捏造的假 D0 在台账内不可证，兜底＝sign_d0 唯一合法写入口
＋账图对账门（identities.tsv 对回账本事件链）另有绊线。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

# 引导（登记形·R129.1 第二步）：本件自己的目录进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根与逻辑键一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
PY = Path(__file__).resolve().parent
LAW = ROOT / "core" / "law"
DEFAULT_POLICY = LAW / "signoff-policy.toml"
DEFAULT_LEDGER = LAW / "signoffs.ndjson"

TOOL = "signoff"
GENESIS = "0" * 16
EVENT_KEYS = frozenset(
    {"kind", "policy", "tier", "disposition", "basis", "changes", "prev", "packet_hash"})
BODY_KEYS = ("policy", "tier", "disposition", "basis", "changes")
# 人签/驳事件（D1 收签流，RUL preflight-screws §三）：基础字段闭集——无时间戳无随机。
# 现版人签事件可带 neighbors（近邻处置全文，RUL probe-layers §三）；修订链上的老版
# 事件按老闭集（六键）验。
HUMAN_EVENT_BASE_KEYS = frozenset(
    {"kind", "policy", "packet_hash", "signer", "reason", "prev"})
HUMAN_EVENT_NEIGHBOR_KEYS = HUMAN_EVENT_BASE_KEYS | {"neighbors"}
HUMAN_KINDS = frozenset({"human_signed", "signoff_rejected"})
# 近邻处置事务的过程事件（RUL probe-layers §三）：withdraw 中断留痕／escalate 转待人裁。
# 过程事件不是裁决——同一包可再走 sign（回炉后重签合法），不进「一包一决」判重面。
PROCESS_KINDS = frozenset({"signoff_blocked_neighbor", "neighbor_escalated"})
PROCESS_EVENT_KEYS = HUMAN_EVENT_NEIGHBOR_KEYS
# 自愿处置事件（RUL probe-trigger-relative）：热集之外、机器近邻清单之内的 distinct 记录。
# 与过程事件同字段闭集；不是裁决，不进「一包一决」判重面。
VOLUNTARY_KIND = "neighbor_disposition"
VOLUNTARY_EVENT_KEYS = HUMAN_EVENT_NEIGHBOR_KEYS
# 撤单事件（signoff_retracted，误事件闭集修正·tombstone 形）：引用被撤行的行指纹
# （event_digest：ev: 全行哈希）＋该行 kind 与 packet_hash＋撤因＋签发人；追加一行、
# 不删任何既有行（append-only 不破）。机械上不区分撤「未提交自误」与「已提交治理
# 动作」——权限在签发人纪律；撤单不可撤（翻案走裁定）。被撤行不再计入台账红线与
# 热集对表（行仍在，可追查），其「一包一决」资格同步失效（撤后重签合法）。
RETRACT_KIND = "signoff_retracted"
RETRACT_TARGET_KEYS = frozenset({"digest", "kind"})
RETRACT_EVENT_KEYS = frozenset(
    {"kind", "policy", "packet_hash", "target", "signer", "reason", "prev"})
# 身份漂移归因（RUL drift-attribution）：旧签包冻结的是「签发时点」的公式身份
# （identity_table）。现语料与包内记录不符时不直接判红——先在**已签包**的身份
# 变迁链里找路；找得到即落 drift_attributed 过程事件（不是裁决，不进一包一决），
# 找不到才红并点名缺哪一段链。只认已签的包（未签改动不构成归因）；本批自身的
# 包可作来源（否则「要签才发现漂移、漂移不归因就签不了」死锁）。
DRIFT_KIND = "drift_attributed"
# 归因只认**已成仓库**的签核事件：人签／证据签／代签。delegated_signed 是
# 「有授权状的机器签」，与 evidence_signed 同级；被拒签（撤销／越界／过期）不落账，
# 自然不入图——只认真正落账成功的那一行。
DRIFT_SIGNED_KINDS = frozenset({"human_signed", "evidence_signed", "delegated_signed"})
DRIFT_EVENT_KEYS = frozenset(
    {"kind", "policy", "packet_hash", "signer", "reason", "prev", "drift"})
# 近邻处置三值（闭集）——与政策件 [neighbors].actions 双面绑，恰等才肯载。
NEIGHBOR_ACTIONS = frozenset({"distinct", "withdraw", "escalate"})

# 代码可产的机械信号（闭集）——与政策件 [signals] 双面绑，恰等才肯载。
SIGNALS = frozenset({
    "facts_added", "facts_removed", "expressions_changed", "contexts_changed",
    "edges_changed", "identities_changed", "axioms_changed", "tiers_demoted",
    "symbols_changed", "sorts_changed", "terms_changed", "policy_changed",
})
# 代码可产的变更种类（闭集）——与政策件 [change_kinds] 双面绑。
CHANGE_KINDS = frozenset({
    "label", "gloss", "expression", "context", "edge", "identity",
    "axiom", "added", "removed", "demoted",
    "symbols_changed", "sorts_changed", "terms_changed", "policy_changed",
})
# 处置闭集（RUL signoff-scope-v2 起扩 evidence）——与政策件 [policy].dispositions 双面绑。
DISPOSITIONS = frozenset({"auto", "evidence", "packet", "ruling"})
# 变更种类 → 机械信号（label／gloss 不触发任何信号：那是 D0 容许的残差）。
_KIND_TO_SIGNAL = {
    "expression": "expressions_changed", "context": "contexts_changed",
    "edge": "edges_changed", "identity": "identities_changed",
    "demoted": "tiers_demoted", "axiom": "axioms_changed",
    "symbols_changed": "symbols_changed", "sorts_changed": "sorts_changed",
    "terms_changed": "terms_changed", "policy_changed": "policy_changed",
}
# 内容类事件（evidence_signed）与证据包六件（RUL signoff-scope-v2）：
# 六件缺一不签；判据住政策件 [evidence].items，代码与政策双面绑。
EVIDENCE_KIND = "evidence_signed"
EVIDENCE_ITEMS = ("witness_bidirectional", "derive_counterexample", "lean_semantic",
                  "identity_wave", "semantic_diff", "expected_false", "tide_closure")
# 方向类信号（RUL signoff-scope-v2）：动公理（语句／上下文）、退档、政策面变更。
# 内容类证据档必须 all_absent 覆盖它们——混合批落空 → on_unmatched ruling
# （机器不替人挡方向）。
DIRECTION_SIGNALS = frozenset({"axioms_changed", "contexts_changed", "tiers_demoted",
                               "policy_changed"})
EVIDENCE_ITEM_LABELS = {
    "witness_bidirectional": "① 受影响公式的见证双向（每条至少一正一反）",
    "derive_counterexample": "② 受影响推导边的反例搜索结果（有红即拒）",
    "lean_semantic": "③ lean_sketch --semantic 绿且降级数不增",
    "identity_wave": "④ 身份波清单＋rebase 申报齐",
    "semantic_diff": "⑤ 语义差异摘要（人可读）",
    "expected_false": "⑥ 本次预期的 expected=false 逐条列档",
    "tide_closure": "⑦ 潮汐闭合证明（仅删除类必带）",
}
EVIDENCE_EVENT_KEYS = frozenset({
    "kind", "policy", "tier", "disposition", "basis", "changes",
    "evidence", "prev", "packet_hash",
})

# 代签授权（RUL sign-mandate）：授权状事件闭集、档位闭集、四类禁区、行字段闭集。
# 判据住政策件 [mandate] 段，代码与政策双面绑；授权状账本只追加、hash 链。
DELEGATED_KIND = "delegated_signed"
MANDATE_EVENTS = frozenset({"granted", "revoked", "expired"})
MANDATE_TIERS = frozenset({"E1", "E2", "D1"})
MANDATE_FORBIDDEN = frozenset({"mandate", "revoke", "retract", "axiom"})
MANDATE_KEYS = frozenset({
    "mandate_id", "event", "principal", "delegate", "scope", "signals", "axioms",
    "from", "to", "max_uses", "used", "reason", "packet_hash", "prev", "hash",
})
MANDATE_PACKET_KEYS = frozenset({
    "kind", "mandate_id", "principal", "delegate", "scope", "signals", "axioms",
    "from", "to", "max_uses", "reason", "policy", "packet_hash",
})
MANDATE_PACKET_KINDS = frozenset({"mandate", "mandate_revoke"})
DEFAULT_MANDATE_LEDGER = LAW / "sign-mandates.ndjson"
DEFAULT_MANDATE_PACKET_STORE = ROOT / "generated" / "model" / "signoff-packets"
DEFAULT_EVIDENCE_PACKET_STORE = ROOT / "generated" / "model" / "signoff-evidence-packets"
# 代签事件字段闭集：基础键＋mandate_id 回溯＋mandate 全文＋actor；内容类另带 evidence。
# mandate_id 是顶层的机械回溯键（取自 --delegate 的 m:…）；mandate 字典保留授权状全文。
DELEGATED_BASE_KEYS = frozenset({
    "kind", "policy", "tier", "disposition", "basis", "changes", "prev",
    "packet_hash", "mandate", "mandate_id", "actor", "reason",
})
DELEGATED_EVENT_KEYS = DELEGATED_BASE_KEYS | {"evidence"}
# 历史代签行（mandate_id 字段入 schema 之前签的）无此键：检查面显式豁免并注 legacy，
# 不追改旧行（append-only 冻结闭集）。
LEGACY_DELEGATED_BASE_KEYS = DELEGATED_BASE_KEYS - {"mandate_id"}
LEGACY_DELEGATED_EVENT_KEYS = DELEGATED_EVENT_KEYS - {"mandate_id"}

# 签核包六件套章节（闭集，有序呈现）——与政策件 [packet].sections 双面绑。
PACKET_SECTIONS = ("changes", "blast_closure", "dedup_scan", "gloss_lint",
                   "rt_four_check", "neighbors")
# 包文件字段（闭集）——与政策件 [packet].fields 双面绑；含六件章节与双哈希。
PACKET_FIELDS = frozenset({
    "policy", "tier", "tier_name", "disposition", "basis",
    "changes", "change_detail", "identity_table", "signals",
    "blast_closure", "dedup_scan", "gloss_lint", "rt_four_check", "neighbors",
    "packet_hash", "content_hash",
})
# basis 摘要键（闭集）：六件逐项绑进 packet_hash——篡改包内任一字段必红其一。
BASIS_DIGEST_KEYS = frozenset({
    "identities_digest", "closure_digest", "dedup_digest", "lint_digest", "rt_digest",
    "neighbors_digest",
})


def emit(status: str, detail, code: int) -> int:
    from page_ledger.policy import receipt_with_mode  # noqa: PLC0415 晚加载：回执并会话覆盖字段
    payload = receipt_with_mode({"tool": TOOL, "status": status, "detail": detail,
                                 "forms_pending": []})
    print(json.dumps(payload, ensure_ascii=False))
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
    if set(dispositions) != DISPOSITIONS:
        raise PolicyError(f"处置闭集与代码双面绑失败：政策 {sorted(set(dispositions))}，"
                          f"代码 {sorted(DISPOSITIONS)}——改处置集必须换政策件并再走裁定")
    if head["on_unmatched"] not in dispositions:
        raise PolicyError("on_unmatched 必须在 dispositions 闭集内")
    if not (isinstance(head["event_kinds"], list) and head["event_kinds"]):
        raise PolicyError("event_kinds 须非空列表")
    if EVIDENCE_KIND not in head["event_kinds"]:
        raise PolicyError(f"政策 event_kinds 缺 {EVIDENCE_KIND}（内容类机器签事件型）")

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
        if t["disposition"] == "evidence":
            if "allowed_change_kinds" not in t:
                raise PolicyError(f"evidence 档 {t['id']} 必须声明 allowed_change_kinds"
                                  f"（内容类只许内容信号种类）")
            missing = sorted(DIRECTION_SIGNALS - set(aa))
            if missing:
                raise PolicyError(f"evidence 档 {t['id']} 的 all_absent 必须覆盖全部方向类信号，"
                                  f"缺 {missing}——机器不替人挡方向（fail-closed）")
            if set(ap) & DIRECTION_SIGNALS:
                raise PolicyError(f"evidence 档 {t['id']} 的 any_present 只许内容类信号"
                                  f"（收到 {sorted(set(ap) & DIRECTION_SIGNALS)}）")
        for k in t.get("allowed_change_kinds", []):
            if k not in CHANGE_KINDS:
                raise PolicyError(f"档位 {t['id']} 容许未声明变更种类 {k!r}")

    # —— 签核包六件套段（RUL signoff-packet＋probe-layers 近邻节）：字段闭集双面绑 ——
    pkt = doc.get("packet")
    if not isinstance(pkt, dict):
        raise PolicyError("缺 [packet] 段（签核包六件套字段闭集，RUL signoff-packet）")
    for f in ("ruling", "sections", "fields", "digest_keys", "store"):
        if f not in pkt:
            raise PolicyError(f"[packet] 缺 {f}")
    if sorted(pkt["sections"]) != sorted(PACKET_SECTIONS):
        raise PolicyError(f"六件套章节与代码双面绑失败：政策 {sorted(pkt['sections'])}，"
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

    # —— 近邻处置事务段（RUL probe-layers §三）：判据住政策，代码只求值 ——
    nb = doc.get("neighbors")
    if not isinstance(nb, dict):
        raise PolicyError("缺 [neighbors] 段（近邻处置事务，RUL probe-layers）")
    for f in ("ruling", "topk", "hot_topk", "floor_sim", "actions", "structural_words"):
        if f not in nb:
            raise PolicyError(f"[neighbors] 缺 {f}")
    if not (isinstance(nb["topk"], int) and nb["topk"] >= 1):
        raise PolicyError(f"[neighbors] topk 须 ≥1 整数，收到 {nb['topk']!r}")
    if not (isinstance(nb["hot_topk"], int) and 1 <= nb["hot_topk"] <= nb["topk"]):
        raise PolicyError(f"[neighbors] hot_topk 须 1..topk 内整数，收到 {nb['hot_topk']!r}")
    floor = nb["floor_sim"]
    if not (isinstance(floor, (int, float)) and not isinstance(floor, bool)
            and 0.0 <= float(floor) < 1.0):
        raise PolicyError(f"[neighbors] floor_sim 须 [0,1) 内数，收到 {floor!r}")
    if VOLUNTARY_KIND not in doc["policy"]["event_kinds"]:
        raise PolicyError(f"政策 event_kinds 缺 {VOLUNTARY_KIND}（自愿处置事件型）")
    if RETRACT_KIND not in doc["policy"]["event_kinds"]:
        raise PolicyError(f"政策 event_kinds 缺 {RETRACT_KIND}（撤单事件型）")
    if DRIFT_KIND not in doc["policy"]["event_kinds"]:
        raise PolicyError(f"政策 event_kinds 缺 {DRIFT_KIND}（身份漂移归因过程事件型）")
    drift = doc.get("drift")
    if not (isinstance(drift, dict) and isinstance(drift.get("ruling"), str)
            and drift["ruling"].strip()):
        raise PolicyError("缺 [drift] 段或 ruling 指针（身份漂移归因，RUL drift-attribution）")
    if set(nb["actions"]) != NEIGHBOR_ACTIONS:
        raise PolicyError(f"处置三值与代码双面绑失败：政策 {sorted(nb['actions'])}，"
                          f"代码 {sorted(NEIGHBOR_ACTIONS)}——改处置集必须换政策件并再走裁定")
    sw = nb["structural_words"]
    if not (isinstance(sw, list) and sw
            and all(isinstance(w, str) and w.strip() for w in sw)):
        raise PolicyError("[neighbors] structural_words 须非空字符串表（distinct 理由地板词表）")

    # —— 证据包六件段（RUL signoff-scope-v2）：条目闭集双面绑 ——
    ev = doc.get("evidence")
    if not isinstance(ev, dict):
        raise PolicyError("缺 [evidence] 段（证据包六件闭集，RUL signoff-scope-v2）")
    for f in ("ruling", "items"):
        if f not in ev:
            raise PolicyError(f"[evidence] 缺 {f}")
    if not (isinstance(ev["ruling"], str) and ev["ruling"].strip()):
        raise PolicyError("[evidence] ruling 须非空字符串（立制裁定指针）")
    if tuple(ev["items"]) != EVIDENCE_ITEMS:
        raise PolicyError(f"证据包六件与代码双面绑失败：政策 {ev['items']}，"
                          f"代码 {list(EVIDENCE_ITEMS)}——缺一不签")

    # —— 代签授权段（RUL sign-mandate）：授权状闭集与代码双面绑 ——
    md = doc.get("mandate")
    if not isinstance(md, dict):
        raise PolicyError("缺 [mandate] 段（代签授权闭集，RUL sign-mandate）")
    for f in ("ruling", "ledger", "packet_store", "events", "tiers", "forbidden"):
        if f not in md:
            raise PolicyError(f"[mandate] 缺 {f}")
    if not (isinstance(md["ruling"], str) and md["ruling"].strip()):
        raise PolicyError("[mandate] ruling 须非空字符串（立制裁定指针）")
    for f in ("ledger", "packet_store"):
        v = md[f]
        if not (isinstance(v, str) and v and not v.startswith("/") and ".." not in v):
            raise PolicyError(f"[mandate] {f} 须为仓内相对路径，收到 {v!r}")
    if md["packet_store"] != pkt["store"]:
        raise PolicyError(f"[mandate].packet_store 必须与 [packet].store 同仓（不另立目录）："
                          f"{md['packet_store']!r} ≠ {pkt['store']!r}")
    if set(md["events"]) != MANDATE_EVENTS:
        raise PolicyError(f"授权状事件闭集与代码双面绑失败：政策 {sorted(md['events'])}，"
                          f"代码 {sorted(MANDATE_EVENTS)}")
    if set(md["tiers"]) != MANDATE_TIERS:
        raise PolicyError(f"授权档位闭集与代码双面绑失败：政策 {sorted(md['tiers'])}，"
                          f"代码 {sorted(MANDATE_TIERS)}")
    if set(md["forbidden"]) != MANDATE_FORBIDDEN:
        raise PolicyError(f"四类禁区与代码双面绑失败：政策 {sorted(md['forbidden'])}，"
                          f"代码 {sorted(MANDATE_FORBIDDEN)}")
    for kind in (DELEGATED_KIND, "mandate_granted", "mandate_revoked"):
        if kind not in head["event_kinds"]:
            raise PolicyError(f"政策 event_kinds 缺 {kind}（代签授权事件型）")

    # —— 政策修订链（RUL probe-layers §五）：被取代版本＋其签发时冻结闭集 ——
    seen_fp: set[str] = set()
    for i, s in enumerate(doc.get("superseded", []), start=1):
        tag = f"[[superseded]] 第 {i} 条"
        for f in ("fingerprint", "human_event_keys", "packet_sections",
                  "packet_fields", "digest_keys"):
            if f not in s:
                raise PolicyError(f"{tag} 缺 {f}")
        fp = s["fingerprint"]
        if not (isinstance(fp, str) and fp.startswith("sp:") and len(fp) == 19):
            raise PolicyError(f"{tag} fingerprint 须形如 sp:<16hex>，收到 {fp!r}")
        if fp in seen_fp:
            raise PolicyError(f"{tag} fingerprint 重复：{fp}")
        seen_fp.add(fp)
        if not all(isinstance(s[k], list) and s[k] for k in ("packet_sections", "digest_keys")):
            raise PolicyError(f"{tag} packet_sections／digest_keys 须非空列表")
        if not isinstance(s["packet_fields"], list) or not s["packet_fields"]:
            raise PolicyError(f"{tag} packet_fields 须非空列表")
        # 冻结闭集只许两种：近邻批之前（五件套）或近邻批之后（六件套含 neighbors）。
        # 不按「有没有 neighbors」一刀切——修订链必须容得下近邻时代的再修订。
        got = (frozenset(s["packet_sections"]), frozenset(s["packet_fields"]),
               frozenset(s["digest_keys"]))
        pre = (frozenset(set(PACKET_SECTIONS) - {"neighbors"}),
               frozenset(PACKET_FIELDS - {"neighbors"}),
               frozenset(BASIS_DIGEST_KEYS - {"neighbors_digest"}))
        now = (frozenset(PACKET_SECTIONS), frozenset(PACKET_FIELDS),
               frozenset(BASIS_DIGEST_KEYS))
        if got not in (pre, now):
            raise PolicyError(f"{tag} 冻结闭集不合两式（五件套或六件套含 neighbors），"
                              f"收到 sections={sorted(s['packet_sections'])}")
        want_human = (HUMAN_EVENT_BASE_KEYS if got == pre
                      else HUMAN_EVENT_NEIGHBOR_KEYS)
        if set(s["human_event_keys"]) != want_human:
            raise PolicyError(f"{tag} human_event_keys 与冻结闭集不配"
                              f"（{'六件套需带 neighbors' if got == now else '五件套六键'}）")


def schema_for(policy: dict, fingerprint: str) -> dict | None:
    """按政策版本取包/事件口径：现版→代码常量；修订链上版本→冻结闭集；其余→None（红）。

    返回 {sections, fields, digest_keys, human_keys}；human_keys＝人签事件容许键集列表
    （现版＝基础键或基础键+neighbors；老版＝恰基础键）。
    """
    if fingerprint == policy["_version"]:
        return {"sections": PACKET_SECTIONS, "fields": PACKET_FIELDS,
                "digest_keys": BASIS_DIGEST_KEYS,
                "human_keys": [HUMAN_EVENT_BASE_KEYS, HUMAN_EVENT_NEIGHBOR_KEYS]}
    for s in policy.get("superseded", []):
        if s["fingerprint"] == fingerprint:
            # 近邻时代的冻结闭集：neighbors 是可选件（热集空时可省），故容两式；
            # 近邻批之前只容六键。
            human = ([HUMAN_EVENT_BASE_KEYS, HUMAN_EVENT_NEIGHBOR_KEYS]
                     if "neighbors" in s["packet_sections"]
                     else [HUMAN_EVENT_BASE_KEYS])
            return {"sections": tuple(s["packet_sections"]),
                    "fields": frozenset(s["packet_fields"]),
                    "digest_keys": frozenset(s["digest_keys"]),
                    "human_keys": human}
    return None


def known_fingerprints(policy: dict) -> set[str]:
    """现版＋修订链上的全部政策指纹（红线一求值面）。"""
    return {policy["_version"]} | {s["fingerprint"] for s in policy.get("superseded", [])}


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


def evidence_tiers(pol: dict) -> dict[str, dict]:
    """政策里处置＝evidence 的档位（现行＝E1；内容类机器凭证据包签，由政策求值）。"""
    return {t["id"]: t for t in pol["tier"] if t["disposition"] == "evidence"}


# ==========================================================================
# 一之二、资产声明（批 87）：参数值与数据件也能签
#   ——数据件不是法条，签核面照样收：声明一条资产＝{id, path, pointer, value,
#   basis}，包记文件 sha256＋指针现值；签后文件或字段一变，check 报「资产漂移」，
#   该条不再算已签（失败关闭，不静默通过）。声明件住 core/law/assets.toml，
#   代码只求值；制造包走 `signoff.py asset <id>`，签名走既有 `signoff.py sign`。
# ==========================================================================
ASSET_DECLARATION = LAW / "assets.toml"
ASSET_WHOLE_FILE = "<whole-file>"
ASSET_PREFIX = "assert:"


class AssetError(Exception):
    """资产声明不合口径／现盘与声明不符／指针读不到——一律失败关闭。"""


def load_assets(path: Path | None = None) -> dict[str, dict]:
    """读资产声明件；返回 {id: entry}。缺件／缺字段／重名／路径出仓即拒载。"""
    p = path if path is not None else ASSET_DECLARATION
    try:
        doc = tomllib.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise AssetError(f"资产声明件不在场：{p}") from e
    except tomllib.TOMLDecodeError as e:
        raise AssetError(f"资产声明件不是合法 TOML：{e}") from e
    rows = doc.get("asset")
    if not isinstance(rows, list):
        raise AssetError("资产声明件缺 [[asset]] 表")
    out: dict[str, dict] = {}
    for i, row in enumerate(rows, start=1):
        tag = f"[[asset]] 第 {i} 条"
        if not isinstance(row, dict):
            raise AssetError(f"{tag} 不是表")
        for f in ("id", "path", "pointer", "value", "basis"):
            if f not in row:
                raise AssetError(f"{tag} 缺 {f}")
        aid = row["id"]
        if not (isinstance(aid, str) and aid.strip()):
            raise AssetError(f"{tag} id 须非空字符串")
        if aid in out:
            raise AssetError(f"{tag} id 重复：{aid}")
        rel = row["path"]
        if not (isinstance(rel, str) and rel and not rel.startswith("/")
                and ".." not in Path(rel).parts):
            raise AssetError(f"{tag} path 须仓内相对路径，收到 {rel!r}")
        if not (isinstance(row["pointer"], str) and row["pointer"].strip()):
            raise AssetError(f"{tag} pointer 须非空字符串")
        if not (isinstance(row["basis"], str) and row["basis"].strip()):
            raise AssetError(f"{tag} basis 须非空字符串（哪几局读数支撑）")
        if not isinstance(row["value"], (str, int, float)) or isinstance(row["value"], bool):
            raise AssetError(f"{tag} value 须字符串／整数／浮点数")
        out[aid] = dict(row)
    return out


def _asset_path(entry: dict, root: Path | None = None) -> Path:
    base = Path(root) if root is not None else ROOT
    path = base / entry["path"]
    if not path.is_file():
        raise AssetError(f"资产 {entry['id']} 的 path 不在场：{entry['path']}")
    return path


def _resolve_pointer(doc, pointer: str, aid: str):
    cur = doc
    for part in pointer.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise AssetError(f"资产 {aid} 的 pointer 不在场：{pointer}（断在 {part}）")
        cur = cur[part]
    return cur


def asset_current(entry: dict, root: Path | None = None) -> dict:
    """现盘现值：整件资产值＝sha256:<64hex>；字段资产值＝TOML 指针处的值。"""
    path = _asset_path(entry, root)
    data = path.read_bytes()
    file_sha = hashlib.sha256(data).hexdigest()
    pointer = entry["pointer"]
    if pointer == ASSET_WHOLE_FILE:
        value = "sha256:" + file_sha
    else:
        try:
            doc = tomllib.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
            raise AssetError(f"资产 {entry['id']} 的 path 不是合法 TOML：{e}") from e
        value = _resolve_pointer(doc, pointer, entry["id"])
    return {"value": value, "file_sha256": file_sha, "path": entry["path"],
            "pointer": pointer}


def _asset_change(doc: dict) -> dict | None:
    """包内资产声明条目（changes[].fact_id 形如 assert:<id>）；非资产包＝None。"""
    for ch in doc.get("changes") or []:
        if isinstance(ch, dict) and str(ch.get("fact_id", "")).startswith(ASSET_PREFIX):
            return ch
    return None


def asset_ids_in_packet(doc: dict) -> list[str]:
    out = []
    for ch in doc.get("changes") or []:
        if isinstance(ch, dict):
            fid = str(ch.get("fact_id", ""))
            if fid.startswith(ASSET_PREFIX):
                out.append(fid[len(ASSET_PREFIX):])
    return out


def _asset_detail(doc: dict) -> dict | None:
    ch = _asset_change(doc)
    if ch is None:
        return None
    for row in doc.get("change_detail") or []:
        if isinstance(row, dict) and row.get("fact_id") == ch.get("fact_id"):
            detail = row.get("detail")
            return detail if isinstance(detail, dict) else None
    return None


def build_asset_packet(asset_id: str, declaration_path: Path | None = None,
                       policy: dict | None = None,
                       root: Path | None = None) -> dict:
    """纯函数：读声明 → 校验 path 里 pointer 的现值 == 声明值 → 产资产签核包。

    包与 D1 包同字段闭集（check_packet_file 照旧四查）；资产元数据（文件 sha256、
    声明值、指针、basis）住 change_detail，签名后文件或字段一变即由 check_assets
    报漂移。声明与现盘不符即拒产包（失败关闭，不带病签）。
    """
    pol = policy if policy is not None else load_policy()
    entries = load_assets(declaration_path)
    if asset_id not in entries:
        raise AssetError(f"资产声明件里没有 id={asset_id!r}")
    entry = entries[asset_id]
    cur = asset_current(entry, root)
    if cur["value"] != entry["value"]:
        raise AssetError(f"资产 {asset_id} 声明值与现盘不符：声明 {entry['value']!r}，"
                         f"现盘 {cur['value']!r}（{entry['path']}::{entry['pointer']}）")
    fid = ASSET_PREFIX + asset_id
    detail = {"asset_id": asset_id, "path": entry["path"], "pointer": entry["pointer"],
              "declared": entry["value"], "value": cur["value"],
              "file_sha256": cur["file_sha256"], "basis": entry["basis"],
              "note": str(entry.get("note", ""))}
    identity_table = [[fid, cur["file_sha256"], cur["file_sha256"]]]
    empty: list = []
    neighbors = {"sim": None, "topk": int(pol["neighbors"]["topk"]),
                 "eye_policy": None, "eyes": [], "by_fact": []}
    rt = {"problems": [], "by_check": {}, "stats": {}}
    basis = {
        "facts": 0,
        "identities_stable": 1,
        "identities_digest": "idx:" + sha16(_canon(identity_table)),
        "closure_digest": "cl:" + sha16(_canon(empty)),
        "dedup_digest": "dd:" + sha16(_canon(empty)),
        "lint_digest": "gl:" + sha16(_canon(empty)),
        "rt_digest": "rt:" + sha16(_canon(rt)),
        "neighbors_digest": "nb:" + sha16(_canon(neighbors)),
    }
    policy_meta = {"id": pol["policy"]["id"], "version": pol["_version"]}
    changes = [{"fact_id": fid, "kinds": []}]
    packet = {
        "policy": policy_meta,
        "tier": "D1",
        "tier_name": f"资产声明（{fid}）",
        "disposition": "packet",
        "basis": basis,
        "changes": changes,
        "change_detail": [{"fact_id": fid, "kinds": [], "detail": detail}],
        "identity_table": identity_table,
        "signals": {},
        "blast_closure": empty,
        "dedup_scan": empty,
        "gloss_lint": empty,
        "rt_four_check": rt,
        "neighbors": neighbors,
    }
    packet["packet_hash"] = _packet_hash(
        _hashed_body(policy_meta, packet["tier"], packet["disposition"], basis, changes))
    packet["content_hash"] = _content_hash(packet)
    return packet


def write_asset_packet(asset_id: str, declaration_path: Path | None = None,
                       policy: dict | None = None, root: Path | None = None,
                       store: Path | None = None) -> tuple[dict, Path]:
    """产包并落包仓（名字 assert-<id>.json）；返回（包，路径）。"""
    pol = policy if policy is not None else load_policy()
    packet = build_asset_packet(asset_id, declaration_path, pol, root)
    path = write_packet_file(packet, f"assert-{asset_id}", pol, store=store)
    return packet, path


def _latest_asset_signatures(events: list[dict], packets: dict[str, tuple[str, dict]],
                             retracted: set[int]) -> dict[str, int]:
    """资产 id → 最后一条未撤人签事件的行号（按台账顺序，后签覆盖先签）。"""
    latest: dict[str, int] = {}
    for i, ev in enumerate(events):
        if i in retracted or ev.get("kind") != "human_signed":
            continue
        found = packets.get(ev.get("packet_hash"))
        if found is None:
            continue
        for aid in asset_ids_in_packet(found[1]):
            latest[aid] = i
    return latest


# ── 页账读面统一件（R115.2／R115.4b）──────────────────────────────────────
# read_mode=page_ledger 时，签收读面的一切状态（授权状、撤单目标、资产签线）
# 都从页账（＋包仓）还原——core/law/signoffs.ndjson 与 sign-mandates.ndjson 是
# 旧账，页账模式不读不写（legacy 读法一字不改，R98.6）。


def _page_signoff_pages(root, policy: dict | None = None) -> list[dict]:
    """页账签收页（store 迭代序＝落盘序；读面统一来源）。"""
    from page_ledger import signoff_pages as _sp  # noqa: PLC0415
    from page_ledger.store import PageStore  # noqa: PLC0415
    pol = policy if policy is not None else load_policy()
    store = PageStore(Path(root), policy=pol)
    return [page for page in store.iter_pages()
            if page.get("kind") in _sp.PAGE_KINDS]


def _page_old_kind(page) -> str:
    """页 → 旧行 kind（OLD_KIND_MAP 反查：页 kind＋decision/verdict/process）。"""
    from page_ledger import signoff_pages as _sp  # noqa: PLC0415
    public = page.get("public") or {}
    kind = page.get("kind")
    for old, mapped in _sp.OLD_KIND_MAP.items():
        if mapped.get("kind") != kind:
            continue
        if all(public.get(field) == want
               for field, want in mapped.items() if field != "kind"):
            return old
    return ""


def _page_mandate_rows(root, policy: dict | None = None,
                       mandate_packet_dirs=()) -> tuple[list[dict], list[str]]:
    """页账授权状状态行（R115.4b）——granted/revoked 由 live 人签页＋授权状包还原。

    grant 的授权人签页 packet_hash 须指到授权状包（kind=mandate）；revoke 的指到
    mandate_revoke 包（按 mandate_id 关联原 grant）。used＝signoff_delegated 页按
    public.mandate_id 现算（页级撤单生效集剔除）。**切换前（legacy 迁移页）的授权
    状不在本面**——其 used 基线在已封存旧账，页态无从核，宁拒不超授（fail-closed）：
    页账形态下请重新授权（grant 走页即新授权）。
    """
    from page_ledger import signoff_pages as _sp  # noqa: PLC0415
    from page_ledger.store import PageStore  # noqa: PLC0415
    pol = policy if policy is not None else load_policy()
    pages = _page_signoff_pages(root, pol)
    stores = ([_scan_mandate_packets(Path(d)) for d in mandate_packet_dirs]
              if mandate_packet_dirs else [_scan_mandate_packets()])
    packets: dict[str, dict] = {}
    for st in stores:
        for _h, (_tag, doc) in st.items():
            if doc.get("kind") in MANDATE_PACKET_KINDS:
                packets[str(doc.get("packet_hash"))] = doc
    retracted_pids, _src, _fail = _sp.effective_retractions(pages, policy=pol)
    problems: list[str] = []
    used_by_mandate: dict[str, int] = {}
    for page in pages:
        if page.get("kind") != "signoff_delegated":
            continue
        if page.get("page_id") in retracted_pids:
            continue
        mid = str((page.get("public") or {}).get("mandate_id") or "")
        if mid:
            used_by_mandate[mid] = used_by_mandate.get(mid, 0) + 1
    revoked: set[str] = set()
    rows: list[dict] = []
    for page in pages:
        if page.get("kind") != "signoff_human":
            continue
        if page.get("page_id") in retracted_pids:
            continue
        public = page.get("public") or {}
        packet_hash = str(public.get("packet_hash") or "")
        doc = packets.get(packet_hash)
        if not isinstance(doc, dict):
            continue                      # 普通人签页（非授权状包）——不属本面
        mid = str(doc.get("mandate_id") or "")
        if not mid:
            problems.append(f"授权状包缺 mandate_id（packet_hash={packet_hash[:14]}…）")
            continue
        if doc.get("kind") == "mandate_revoke":
            revoked.add(mid)
            continue
        rows.append({
            "mandate_id": mid, "event": "granted",
            "principal": str(doc.get("principal") or ""),
            "delegate": str(doc.get("delegate") or ""),
            "scope": list(doc.get("scope") or []),
            "signals": list(doc.get("signals") or []),
            "axioms": list(doc.get("axioms") or []),
            "from": str(doc.get("from") or ""), "to": str(doc.get("to") or ""),
            "max_uses": doc.get("max_uses"),
            "used": used_by_mandate.get(mid, 0),
            "reason": str(doc.get("reason") or ""),
            "packet_hash": packet_hash, "prev": GENESIS, "hash": "",
        })
    for row in rows:
        if row["mandate_id"] in revoked:
            row["event"] = "revoked"
    return rows, problems


def _page_root_configured(environ=None) -> bool:
    """页根是否已配置（SIH_LEDGER_HOME 非空——页账分支的在场条件）。"""
    env = os.environ if environ is None else environ
    return bool(str(env.get("SIH_LEDGER_HOME", "") or "").strip())


def _is_default_old_ledger(path) -> bool:
    """显式旧签收台账判定：path＝缺省 core/law/signoffs.ndjson 才算「生产旧台账」。

    R115.2 的页账分支只对**缺省旧台账**收口——显式路径（测试/沙箱临时台账）照旧
    走 legacy 读法（那不是生产旧账，读写皆属本面）。
    """
    if path is None:
        return False
    try:
        return Path(path).expanduser().resolve() == DEFAULT_LEDGER.resolve()
    except (OSError, TypeError):
        return False


def _is_default_mandate_ledger(path) -> bool:
    """显式授权状旧账判定（R115.2）：path＝缺省 sign-mandates.ndjson 才算生产旧账。"""
    try:
        return Path(path).expanduser().resolve() == DEFAULT_MANDATE_LEDGER.resolve()
    except OSError:
        return False


def page_read_page_root(policy: dict | None = None) -> Path:
    """页账读面的页根（read_mode=page_ledger；SIH_LEDGER_HOME 现读，fail-closed）。"""
    from page_ledger import read as page_read  # noqa: PLC0415
    return page_read.page_root()


def check_assets(declaration_path: Path | None = None,
                 ledger_path: Path = DEFAULT_LEDGER,
                 packet_dir: Path | None = None,
                 policy: dict | None = None,
                 root: Path | None = None,
                 page_face: bool | None = None) -> tuple[list[str], list[dict]]:
    """资产声明 vs 现盘＋已签包：逐条 ok／drift／missing／unsigned。

    状态语义：
      - signed   ：有未撤人签事件，且现盘文件 sha256／字段值／path／pointer 与包内
                   签名记录逐项相同；
      - drift    ：声明值与现盘不符，或签后文件／字段／目标变了（签名失效）；
      - missing  ：声明件缺字段、path 不在场、指针读不到（失败关闭，不静默通过）；
      - unsigned ：声明在场但尚无资产签核事件（不红，报数）。
    drift 与 missing 进红单；unsigned 只报数。
    """
    try:
        pol = policy if policy is not None else load_policy()
    except PolicyError as e:
        return [f"政策件不可载：{e}"], []
    try:
        entries = load_assets(declaration_path)
    except AssetError as e:
        return [f"资产声明不可载：{e}"], []
    store = packet_dir if packet_dir is not None else packet_store(pol)
    packets = _scan_packets(store)
    if (page_face is not False and signoff_page_read_enabled()
            and (ledger_path is None or _is_default_old_ledger(ledger_path))
            and _page_root_configured()):
        # 页账读面（R115.2）：签线从页账 human 页还原（页级撤单生效集剔除）——
        # 不读旧签收台账；event_line 报页序（拓扑序＝因果序）。只对缺省旧台账收口
        # （ledger_path=None＝调用方知道自己在页模式——如 _check_from_pages）。
        from page_ledger import signoff_pages as _sp  # noqa: PLC0415
        pages = _page_signoff_pages(page_read_page_root(), pol)
        retracted_pids, _src, _fail = _sp.effective_retractions(pages, policy=pol)
        events = []
        retracted = set()
        for i, page in enumerate(pages):
            public = page.get("public") or {}
            okind = _page_old_kind(page)
            events.append({"kind": okind or "",
                           "packet_hash": str(public.get("packet_hash") or ""),
                           "page_id": page.get("page_id")})
            if page.get("page_id") in retracted_pids:
                retracted.add(i)
        problems = []
    else:
        events, bad = load_events(ledger_path)
        problems = list(bad)
        retracted, _src, _fail = _resolve_retractions(events)
    latest = _latest_asset_signatures(events, packets, retracted)
    rows: list[dict] = []
    for aid in sorted(entries):
        entry = entries[aid]
        row = {"id": aid, "path": entry["path"], "pointer": entry["pointer"],
               "declared": entry["value"], "basis": entry["basis"],
               "note": str(entry.get("note", "")), "current": None,
               "file_sha256": None, "status": "unsigned", "packet_hash": None,
               "event_line": None}
        try:
            cur = asset_current(entry, root)
        except AssetError as e:
            row["status"] = "missing"
            problems.append(f"资产声明缺失：{aid} {e}——失败关闭")
            rows.append(row)
            continue
        row.update({"current": cur["value"], "file_sha256": cur["file_sha256"]})
        if cur["value"] != entry["value"]:
            row["status"] = "drift"
            problems.append(f"资产漂移：{aid} 声明值 {entry['value']!r} ≠ 现盘 "
                            f"{cur['value']!r}（{entry['path']}::{entry['pointer']}）")
            rows.append(row)
            continue
        if aid not in latest:
            rows.append(row)
            continue
        idx = latest[aid]
        ev = events[idx]
        doc = packets[ev["packet_hash"]][1]
        detail = _asset_detail(doc) or {}
        row["packet_hash"] = ev["packet_hash"]
        row["event_line"] = idx + 1
        drift: list[str] = []
        if detail.get("value") != cur["value"]:
            drift.append(f"字段值 签 {detail.get('value')!r} → 现 {cur['value']!r}")
        if detail.get("file_sha256") != cur["file_sha256"]:
            drift.append(f"文件 sha 签 {str(detail.get('file_sha256'))[:12]}… → "
                         f"现 {cur['file_sha256'][:12]}…")
        if detail.get("path") != entry["path"]:
            drift.append(f"path 签 {detail.get('path')!r} → 现 {entry['path']!r}")
        if detail.get("pointer") != entry["pointer"]:
            drift.append(f"pointer 签 {detail.get('pointer')!r} → 现 {entry['pointer']!r}")
        if drift:
            row["status"] = "drift"
            problems.append(f"资产漂移：{aid} 签后目标已变（{'；'.join(drift)}；"
                            f"包 {ev['packet_hash']} 失效，须重产重签）")
        else:
            row["status"] = "signed"
        rows.append(row)
    return problems, rows


# ==========================================================================
# 二、快照：fact_id → （表达式、公理上下文、派生上游、身份、档、标签、人话）
#         ＋公理语句集；classify 只比对快照，不重算身份。
# ==========================================================================
def policy_face() -> dict[str, str]:
    """政策信号面：只认三类文件（*-policy.toml／signoff-policy.toml／gate-wiring.toml）。

    返回 {仓内相对路径: 全文 sha256}——分类面只比对这里出现的文件；
    别的文件（词册、符号表、模型书等）各有自己的信号，不冒充 policy_changed。
    """
    out: dict[str, str] = {}
    law = ROOT / "core" / "law"
    candidates = list(law.glob("*-policy.toml"))
    for name in ("signoff-policy.toml", "gate-wiring.toml"):
        p = law / name
        if p.is_file():
            candidates.append(p)
    for path in sorted(candidates):
        if path.is_file():
            out[path.relative_to(ROOT).as_posix()] = hashlib.sha256(
                path.read_bytes()).hexdigest()
    return out


def _is_policy_path(rel: str) -> bool:
    """是否政策信号面文件（分类面守卫：快照多塞了别的路径也不触发）。"""
    p = Path(rel)
    return (p.parent.as_posix() == "core/law"
            and (p.name.endswith("-policy.toml") or p.name == "gate-wiring.toml"))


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
    term_table: dict[str, dict] = {}
    terms_path = ROOT / "core" / "law" / "terms.toml"
    if terms_path.is_file():
        for t in tomllib.loads(terms_path.read_text(encoding="utf-8")).get("term", []):
            term_names.add(t["cn"])
            term_names.update(t.get("aliases", []))
            term_table[t["id"]] = dict(t)
    symbols: dict[str, dict] = {}
    sig_path = ROOT / "core" / "law" / "signature.toml"
    if sig_path.is_file():
        for row in tomllib.loads(sig_path.read_text(encoding="utf-8")).get("symbol", []):
            symbols[row["name"]] = dict(row)
    sorts: dict[str, dict] = {}
    sorts_path = ROOT / "core" / "law" / "sorts.toml"
    if sorts_path.is_file():
        for row in tomllib.loads(sorts_path.read_text(encoding="utf-8")).get("sort", []):
            sorts[row["name"]] = dict(row)
    return {"facts": facts, "axioms": axioms, "claims": claims, "terms": term_names,
            "term_table": term_table, "symbols": symbols, "sorts": sorts,
            "policies": policy_face()}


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
    # —— 内容类三信号（RUL signoff-scope-v2）：符号表 type／term／status、种类表、词册 ——
    # 每条变更带 affects（受影响公式清单）：证据包六件的取证面，不许由人手填。
    bsy, asy = before.get("symbols", {}), after.get("symbols", {})
    for name in sorted(set(bsy) | set(asy)):
        b, a = bsy.get(name), asy.get(name)
        if b is None or a is None:
            det = {"symbols_changed": {"name": name, "added": b is None,
                                       "removed": a is None,
                                       "fields": {"<row>": [b, a]}}}
        else:
            fields = {k: [b.get(k), a.get(k)] for k in ("type", "term", "status")
                      if b.get(k) != a.get(k)}
            if not fields:
                continue
            det = {"symbols_changed": {"name": name, "fields": fields}}
        det["affects"] = _affected_by_symbols(after if a is not None else before, [name])
        changes.append({"fact_id": f"symbols:{name}", "kinds": ["symbols_changed"],
                        "detail": det})
        signals["symbols_changed"] = True

    bso, aso = before.get("sorts", {}), after.get("sorts", {})
    sort_keys = ("cn", "meaning", "lean", "params", "ordered", "numeric")
    for name in sorted(set(bso) | set(aso)):
        b, a = bso.get(name), aso.get(name)
        if b is None or a is None:
            det = {"sorts_changed": {"name": name, "added": b is None,
                                     "removed": a is None}}
            state = after if a is not None else before
        else:
            fields = {k: [b.get(k), a.get(k)] for k in sort_keys if b.get(k) != a.get(k)}
            if not fields:
                continue
            det = {"sorts_changed": {"name": name, "fields": fields}}
            state = after
        sym_names = [sn for sn, row in state.get("symbols", {}).items()
                     if _mentions(str(row.get("type", "")), name)]
        det["affects"] = _affected_by_symbols(state, sym_names)
        changes.append({"fact_id": f"sorts:{name}", "kinds": ["sorts_changed"],
                        "detail": det})
        signals["sorts_changed"] = True

    btt, att = before.get("term_table", {}), after.get("term_table", {})
    term_keys = ("cn", "aliases", "definition", "status", "anchor")
    for tid in sorted(set(btt) | set(att)):
        b, a = btt.get(tid), att.get(tid)
        if b is None or a is None:
            det = {"terms_changed": {"id": tid, "added": b is None, "removed": a is None}}
            state = after if a is not None else before
            row = a if a is not None else b
            words = [str(row.get("cn", "")), *[str(x) for x in row.get("aliases", [])]]
        else:
            fields = {k: [b.get(k), a.get(k)] for k in term_keys if b.get(k) != a.get(k)}
            if not fields:
                continue
            det = {"terms_changed": {"id": tid, "fields": fields}}
            state = after
            words = [str(a.get("cn", "")), *[str(x) for x in a.get("aliases", [])]]
        det["affects"] = _affected_by_term(state, words)
        changes.append({"fact_id": f"terms:{tid}", "kinds": ["terms_changed"],
                        "detail": det})
        signals["terms_changed"] = True

    # —— 政策面信号（方向类）：只认三类文件；别的路径塞进快照也不触发 ——
    bp, ap = before.get("policies", {}), after.get("policies", {})
    for rel in sorted(set(bp) | set(ap)):
        if not _is_policy_path(rel):
            continue
        if bp.get(rel) != ap.get(rel):
            changes.append({
                "fact_id": f"policy:{rel}", "kinds": ["policy_changed"],
                # R130.1：变更项带该件**内容摘要**（before/after sha256，工具算、不手填）
                # ——并进包哈希（见 build_packet 的 changes 面）⇒ 同一法源件的**第二次**
                # 变更造出的包与第一次**不同哈希**（「一包一决」不再把真实施工挡在门外）。
                "before_sha": bp.get(rel), "after_sha": ap.get(rel),
                "detail": {"policy_changed": {"path": rel,
                                              "before": bp.get(rel),
                                              "after": ap.get(rel)}},
            })
            signals["policy_changed"] = True

    changes.sort(key=lambda c: (c["fact_id"], c["kinds"]))
    return signals, changes


def _mentions(text: str, name: str) -> bool:
    """名字是否作为完整记号出现在文本里（前后不得接字母/数字/下划线/点）。"""
    if not name:
        return False
    pat = r"(?<![0-9A-Za-z_.])" + re.escape(name) + r"(?![0-9A-Za-z_.])"
    return re.search(pat, text) is not None


def _affected_by_symbols(state: dict, names: list[str]) -> list[str]:
    """受影响公式＝表达式里出现这些符号名的条目（内容类取证面）。"""
    out: list[str] = []
    for fid in sorted(state.get("facts", {})):
        expr = str(state["facts"][fid].get("expression", ""))
        if any(_mentions(expr, n) for n in names):
            out.append(fid)
    return out


def _affected_by_term(state: dict, words: list[str]) -> list[str]:
    """受影响公式＝人话里用到这些词的条目（词册变的取证面）。"""
    out: list[str] = []
    uniq = sorted({w for w in words if len(w) >= 2})
    for fid in sorted(state.get("facts", {})):
        gloss = str(state["facts"][fid].get("gloss", ""))
        if any(w in gloss for w in uniq):
            out.append(fid)
    return out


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
    """六件之五·RT 四检：调 rt_check 四检面（RT-02/03/04/05），对入库后状态出快照。"""
    sys.path.insert(0, str(PY))
    import rt_check

    problems, stats = rt_check.rt_check(_synthesize_index(after), after["claims"],
                                        frozenset(after["terms"]),
                                        frozenset(after["facts"]))
    by_check: dict[str, list[str]] = {}
    for p in problems:
        by_check.setdefault(p.split("｜")[0], []).append(p)
    return {"problems": problems, "by_check": by_check, "stats": stats}


_NEIGHBOR_KINDS = frozenset({"added", "expression", "context", "edge"})


def _neighbors_section(before: dict, after: dict, changes: list[dict], pol: dict) -> dict:
    """六件之六·近邻节（RUL probe-layers §二＋eye-socket §三）：对本批动「血」的条目
    跑 probe 五层漏斗＋眼睛面。

    面＝before 快照（新条目要加入的那个语料世界），排除本批全部动血条目（防跟自己当
    近邻）；每条收 L4/L5 合并去重 topk（k＝政策 [neighbors].topk）＋热集（定排者前
    eye-policy hot_k 名 ∪ 各提名者追加提名）＋提名原文（anchored 带响应哈希），带
    相似度器铭牌与眼睛清单（eye id＋铭牌哈希＋缺席如实记；换装／换眼对铭牌自动对表）。
    纯求值，只列不判。
    """
    sys.path.insert(0, str(PY))
    import eyes as eyes_mod
    import probe

    excl = sorted({ch["fact_id"] for ch in changes
                   if set(ch["kinds"]) & _NEIGHBOR_KINDS})
    face = probe.face_from_snapshot(before, exclude=frozenset(excl))
    sym_names = probe.load_symbol_names()
    topk = int(pol["neighbors"]["topk"])
    session = eyes_mod.open_eyes()
    by_fact = []
    for fid in excl:
        cur = after["facts"].get(fid)
        if cur is None:            # removed：无从比
            continue
        texts = sorted(c["text"] for c in after["claims"]
                       if fid in c.get("derived_to", []))
        parts = {"label": cur["label"], "gloss": cur["gloss"], "claim": ""}
        if parts["claim"] == "" and texts:
            parts["claim"] = texts[0]
        text = probe.corpus_text(cur["label"], cur["gloss"], texts)
        res = probe.probe_one(cur["expression"], text, face, topk, sym_names,
                              session=session, parts=parts)
        by_fact.append({"fact_id": fid, "entries": res["merged"],
                        "hot": res["hot"], "nominations": res["nominations"]})
    return {"sim": probe.SIM_NAMEPLATE, "topk": topk,
            "eye_policy": session.version, "eyes": session.report(),
            "by_fact": by_fact}


def _current_face(exclude=frozenset()) -> dict:
    """现算面：盘上模型书现读（审计回放的「当前」语料世界，缺省面用）。"""
    return _neighbors_face_from(repo_snapshot(), exclude)


def _blood_fids(doc: dict) -> list[str]:
    """包内动了「血」的条目（近邻面对象）：added／expression／context／edge。"""
    return sorted({ch["fact_id"] for ch in doc.get("changes", [])
                   if set(ch.get("kinds", [])) & _NEIGHBOR_KINDS})


def _neighbors_face_from(snapshot: dict, exclude=frozenset(), term_data=None) -> dict:
    sys.path.insert(0, str(PY))
    import probe
    return probe.face_from_snapshot(snapshot, exclude=exclude, term_data=term_data)



def _hash_bearing_change(ch: dict) -> dict:
    """变更项的**哈希承载面**（R130.1）：fact_id＋kinds＋内容摘要。

    - 政策类（policy_changed）⇒ 带该件 before/after 内容摘要（sha256，工具算）；
    - 其余种类 ⇒ 带 detail 摘要（detail 里有该条改动的前后内容）。
    ⇒ 同一 fact_id 的**不同内容**⇒ 不同包哈希（一包一决不再误挡真实施工）。
    """
    out = {"fact_id": ch["fact_id"], "kinds": ch["kinds"]}
    if "before_sha" in ch or "after_sha" in ch:
        out["before_sha"] = ch.get("before_sha")
        out["after_sha"] = ch.get("after_sha")
    detail = ch.get("detail")
    if detail:
        out["detail_digest"] = "dg:" + sha16(_canon(detail))
    return out


def build_packet(before: dict, after: dict, cls: dict | None = None,
                 policy: dict | None = None) -> dict:
    """纯函数：签核包六件套——变更清单／波及闭包／查重比对／人话 lint／RT 四检／近邻节。

    packet_hash 绑事件体六件（policy／tier／disposition／basis／changes），basis 的
    六条摘要把六件套全部内容压进去；content_hash 再把整包字节绑死——篡改包内
    任一字段，重算必不符（红线三）。
    """
    pol = policy if policy is not None else load_policy()
    c = cls if cls is not None else classify(before, after, pol)
    return _assemble_signoff_packet(pol, c, c["changes"], before, after)


def _assemble_signoff_packet(pol: dict, c: dict, window_changes: list[dict],
                             before: dict, after: dict) -> dict:
    """包装配唯一路径（build_packet 与 build_window_packet 共用；无第二个造包灶）。

    变更清单（window_changes，**原始项**：compute_signals 形，带 detail）决定
    changes／change_detail 与六件套（波及闭包／查重／lint／RT／近邻）——各节都按
    **这一份清单**现算，两个哈希照同一条路（_hashed_body／_content_hash）走。
    """
    bf, af = before["facts"], after["facts"]
    survive = sorted(set(bf) & set(af))
    id_table = [[fid, bf[fid]["identity"], af[fid]["identity"]] for fid in survive]
    blast = _blast_closure(before, after, window_changes)
    dedup = _dedup_scan(before, after, window_changes)
    lint = _gloss_lint_rows(after, window_changes)
    rt = _rt_four_check(after)
    neighbors = _neighbors_section(before, after, window_changes, pol)
    basis = {
        "facts": len(af),
        "identities_stable": sum(1 for fid in survive
                                 if bf[fid]["identity"] == af[fid]["identity"]),
        "identities_digest": "idx:" + sha16(_canon(id_table)),
        "closure_digest": "cl:" + sha16(_canon(blast)),
        "dedup_digest": "dd:" + sha16(_canon(dedup)),
        "lint_digest": "gl:" + sha16(_canon(lint)),
        "rt_digest": "rt:" + sha16(_canon(rt)),
        "neighbors_digest": "nb:" + sha16(_canon(neighbors)),
    }
    policy_meta = {"id": pol["policy"]["id"], "version": pol["_version"]}
    packet = {
        "policy": policy_meta,
        "tier": c["tier"],
        "tier_name": c["tier_name"],
        "disposition": c["disposition"],
        "basis": basis,
        # R130.1：包哈希面（_hashed_body 绑 changes）**绑变更内容**：政策项带该件
        # before/after 内容摘要；其余种类带 detail 摘要（symbols／axioms／terms／sorts
        # 同样有「同 fact_id、同 kinds、不同内容 ⇒ 同哈希」的撞哈希面，一并绑）。
        "changes": [_hash_bearing_change(ch) for ch in window_changes],
        "change_detail": [{"fact_id": ch["fact_id"], "kinds": ch["kinds"],
                           "detail": ch["detail"]} for ch in window_changes],
        "identity_table": id_table,   # 身份对比表：fact_id、before、after
        "signals": {k: v for k, v in c["signals"].items() if v},
        "blast_closure": blast,       # 六件之二：波及闭包（下游点名）
        "dedup_scan": dedup,          # 六件之三：查重比对（判重／疑似／无撞）
        "gloss_lint": lint,           # 六件之四：人话 lint 逐条
        "rt_four_check": rt,          # 六件之五：RT 四检快照
        "neighbors": neighbors,       # 六件之六：近邻节（probe 漏斗 L4/L5，RUL probe-layers）
    }
    packet["packet_hash"] = _packet_hash(
        _hashed_body(policy_meta, c["tier"], c["disposition"], basis, packet["changes"]))
    packet["content_hash"] = _content_hash(packet)
    return packet


def build_window_packet(before: dict, after: dict, per_commit_changes: list[dict],
                        policy: dict | None = None) -> dict:
    """窗口包（R130.3(8)）——变更清单＝窗口内**每一笔法源提交各一份**的变更项拼接。

    为什么要它：页账形态的覆盖门按**内容**覆盖（R130.3(1)／(5)），一个签要盖住
    窗口里的每一笔，包的变更项就得带**每一笔**自己的内容摘要——净窗口差只有一份
    摘要，盖不住链上的每一笔。本函数与 build_packet 走**同一条装配路径**
    （_assemble_signoff_packet）：波及闭包／查重／lint／RT／近邻与 basis 六摘要都按
    这份拼接清单现算，两个哈希照同一条路——**没有「先造后换」这回事**；窗口只有
    一笔时产出与 build_packet **逐字节相同**（考题钉住）。

    per_commit_changes＝每笔提交的原始变更项列表（compute_signals 形、带 detail；
    照提交序拼接——取法见 `py/lawcov.py window <起点> <终点>`，与覆盖门同一套
    snapshot 现算口径）。窗口只有一笔时与 build_packet **逐字节相同**，原因很朴素：
    两路同吃 compute_signals 的同一份清单——它末行本就按 (fact_id, kinds) 排序，
    本函数不再另排（多笔窗口保持逐笔逐项顺序；顺序对覆盖门无影响，索引按
    fact_id＋kind 取候选）。
    """
    pol = policy if policy is not None else load_policy()
    c = classify(before, after, pol)
    # 保持**逐笔、逐项的文档顺序**（compute_signals 产出序：facts → axioms →
    # symbols → sorts → terms → policy）——不排序：按 fact_id 字符串排序会把
    # policy: 排到 sorts:/symbols:/terms: 前面（大写在前），单笔同时改政策件与
    # 词册／符号的提交就不再与 build_packet 逐字节相同（R130.3(8) 复审）。
    # 多笔窗口的顺序对覆盖门无影响（索引按 fact_id＋kind 取候选）。
    window_changes: list[dict] = list(per_commit_changes)
    return _assemble_signoff_packet(pol, c, window_changes, before, after)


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
    只写页形态（R98.5）：不发旧台账也不读旧台账链（prev 不取）——auto_signed
    事件只发一张 signoff_auto 页（页 source＝事件规范形指纹）。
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
    if signoff_page_only_enabled():
        # 只写页账（R98.5）：不发旧台账、也不读旧台账链（prev 不取）——事件整体
        # 只发页；页 source＝事件规范形指纹（_canon 全文哈希，与双写同法，确定性）。
        ev = _build_event(packet["policy"], packet["tier"], packet["disposition"],
                          packet["basis"], packet["changes"], GENESIS)
        _page_dual_write(ev, ledger_path)
        return {"decision": "SIGNED", "event": ev, "packet": packet}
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
# 四之三、内容类机器签（RUL signoff-scope-v2）：证据包六件现算 → evidence_signed
#   硬边界：六件由机器现算，不接受手写填补；缺一件（缺件／算红／算不了）即不签，
#   点名缺第几件——绝不降级为 auto 放行（那会退回「签名＝仪式」）。
# ==========================================================================
REBASE_DIR = LAW / "rebases"
_REBASE_KEYS = ("fact_id", "old", "new", "reason", "ruling")


def _evidence_affected(changes: list[dict]) -> list[str]:
    """证据包取证面：本批变更点名的公式（事实条目＋内容类变更 detail.affects）。"""
    out: set[str] = set()
    for ch in changes:
        fid = str(ch.get("fact_id", ""))
        if not fid.startswith(("symbols:", "sorts:", "terms:")):
            out.add(fid)
        out |= {str(f) for f in (ch.get("detail") or {}).get("affects", [])}
    return sorted(out)


def _load_rebases(directory: Path | None = None) -> list[dict]:
    """读 core/law/rebases/*.toml 的身份变更申报（缺件＝空表；坏件由门另报）。"""
    d = directory if directory is not None else REBASE_DIR
    rows: list[dict] = []
    if not d.is_dir():
        return rows
    for path in sorted(d.glob("*.toml")):
        try:
            doc = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError:
            continue
        for row in doc.get("rebase", []):
            if isinstance(row, dict):
                rows.append(dict(row))
    return rows


def _evidence_witness(before: dict, after: dict, affected: list[str]) -> dict:
    """六件之一：受影响公式的见证双向（每条至少一正一反，且现算必须过）。"""
    sys.path.insert(0, str(PY))
    import witness as wit

    cases = wit.load_cases_all(wit.WITNESS_DIR)
    by_fact: dict[str, list[dict]] = {}
    for c in cases:
        by_fact.setdefault(c.get("fact", ""), []).append(c)
    rows, missing = [], []
    for fid in affected:
        if fid not in after["facts"]:
            continue        # 已删条目：见证面由第七件潮汐闭合证明接管
        cs = by_fact.get(fid, [])
        pos = [c for c in cs if c.get("expected") is True]
        neg = [c for c in cs if c.get("expected") is False]
        fails = []
        for c in cs:
            try:
                ok, why = wit.run_case(c, after["facts"])
            except (wit.EvalError, KeyError, ValueError) as e:
                ok, why = False, f"{type(e).__name__}: {e}"
            if not ok:
                fails.append(f"{c.get('id', '?')}：{why}")
        rows.append({"fact": fid, "positive": len(pos), "negative": len(neg),
                     "run_ok": not fails, "fails": fails[:3]})
        if not pos or not neg or fails:
            missing.append(fid)
    return {"ok": not missing, "rows": rows, "missing": missing}


def _evidence_derive(after: dict, affected: list[str]) -> dict:
    """六件之二：本批波及推导边的反例搜索（三态：成立／不适用／红）。

    - 成立（holds）：该边受本批波及，查过且未找到反例（含夹具不足但未判红——如实记）；
    - 不适用（not_applicable）：该条无上游（根公式，无父真子假可搜），或不受本批波及；
    - 红（red）：该边受本批波及，且在同一模型里查父真∧子假。
    只有「查过且找到反例」才红；不适用不阻断签，但证据包里如实写明。
    全库 195 条边是 derive-check 门的事；签包只查本批波及边（affected 闭包）。
    """
    sys.path.insert(0, str(PY))
    import derive_check as dc

    cases = dc.load_cases(dc.WITNESS_DIR)
    cases_by_fact: dict[str, list[dict]] = {}
    for c in cases:
        cases_by_fact.setdefault(c.get("fact", ""), []).append(c)
    by_id = after["facts"]
    aff = set(affected)
    rows, reds = [], []
    total_edges = sum(len(rec.get("derived_from", [])) for rec in by_id.values())
    for child in sorted(by_id):
        rec = by_id[child]
        parents = list(rec.get("derived_from", []))
        if child not in aff and not (set(parents) & aff):
            continue
        if not parents:
            rows.append({"edge": f"{child} ← （根）", "verdict": "not_applicable",
                         "status": "not_applicable",
                         "basis": "不适用：无上游（根公式，无父真子假可搜）",
                         "red": False})
            continue
        if any(p not in by_id for p in parents):
            rows.append({"edge": f"{child} ← {' ∧ '.join(parents)}", "verdict": "yellow",
                         "status": "unknown",
                         "basis": "父不在册，无从搜（记黄，不冒充红）", "red": False})
            continue
        r = dc.check_edge(child, rec, by_id, cases_by_fact)
        is_red = r["verdict"] == "red"
        rows.append({"edge": r["edge"], "verdict": r["verdict"],
                     "status": "red" if is_red else "holds",
                     "basis": r["basis"], "red": is_red,
                     "counterexample": r.get("counterexample")})
        if is_red:
            reds.append(r["edge"])
    return {"ok": not reds, "edges": rows, "red": reds,
            "scanned_edges": len(rows), "total_edges": total_edges,
            "affected": sorted(aff)}


def _run_lean_sketch_semantic() -> dict:
    """六件之三现算面：真跑 lean_sketch --all --semantic（绿＝退出 0 且无红）。

    找不到 lean／超时／输出不合＝算不了 → 该件不 ok（fail-closed，不静默跳过）。
    降级数不增的基线由 sign_evidence 从台账上一条 evidence_signed 读入。
    """
    import subprocess
    try:
        proc = subprocess.run(
            [sys.executable, str(PY / "lean_sketch.py"), "--all", "--semantic"],
            capture_output=True, text=True, cwd=str(ROOT), timeout=1800)
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "reason": f"lean_sketch 起不来：{type(e).__name__}: {e}"}
    last = ""
    for line in proc.stdout.splitlines():
        if line.strip().startswith("{"):
            last = line.strip()
    try:
        doc = json.loads(last) if last else {}
    except json.JSONDecodeError:
        doc = {}
    if proc.returncode != 0 or doc.get("status") != "ok":
        tail = " / ".join((proc.stdout or proc.stderr).strip().splitlines()[-3:])
        return {"ok": False, "reason": f"lean_sketch --semantic 不绿：{tail[:300]}"}
    degrade = (doc.get("detail") or {}).get("degraded")
    if not isinstance(degrade, int):
        return {"ok": False, "reason": "lean_sketch 输出缺 degraded 计数（算不了）"}
    return {"ok": True, "degrade": degrade,
            "typed_books": (doc.get("detail") or {}).get("typed_books", []),
            "fallback_books": (doc.get("detail") or {}).get("fallback_books", []),
            "legacy_books": (doc.get("detail") or {}).get("legacy_books", [])}


def _evidence_lean(before: dict, after: dict, baseline, runner) -> dict:
    """六件之三：lean_sketch --semantic 绿且降级数不增（基线＝上一条 evidence_signed）。"""
    res = (runner or _run_lean_sketch_semantic)()
    out = {"ok": False, "baseline": baseline, **res}
    if not res.get("ok"):
        out.setdefault("reason", "算不了")
        return out
    degrade = res["degrade"]
    if baseline is not None and degrade > baseline:
        out["reason"] = f"降级数增加：基线 {baseline} → 本批 {degrade}（不增才签）"
        return out
    out["ok"] = True
    out["reason"] = f"绿；降级 {degrade}" + ("（无基线，首次）" if baseline is None
                                             else f" ≤ 基线 {baseline}")
    return out


def _evidence_identity(before: dict, after: dict, rebases: list[dict]) -> dict:
    """六件之四：身份波清单＋rebase 申报齐（每条身份变动逐条对申报，缺一即不签）。"""
    changed, rows, missing = [], [], []
    for fid in sorted(set(before["facts"]) & set(after["facts"])):
        old, new = before["facts"][fid]["identity"], after["facts"][fid]["identity"]
        if old == new:
            continue
        changed.append(fid)
        hit = [r for r in rebases
               if r.get("fact_id") == fid and r.get("old") == old and r.get("new") == new]
        rows.append({"fact": fid, "old": old, "new": new,
                     "declared": bool(hit),
                     "ruling": hit[0].get("ruling") if hit else None})
        if not hit:
            missing.append(fid)
    return {"ok": not missing, "changed": changed, "rows": rows, "missing": missing}


def _semantic_diff_lines(changes: list[dict]) -> list[str]:
    """六件之五：人可读语义差异摘要——改了哪几条、从什么改成什么（机器现算）。"""
    lines: list[str] = []
    for ch in changes:
        fid, kinds = ch["fact_id"], ch["kinds"]
        detail = ch.get("detail") or {}
        if "symbols_changed" in detail:
            d = detail["symbols_changed"]
            if d.get("added") or d.get("removed"):
                lines.append(f"符号 {d.get('name')}：{'新增' if d.get('added') else '删除'}")
            for k, (b, a) in (d.get("fields") or {}).items():
                lines.append(f"符号 {d.get('name')}：{k} 从 {b!r} 改成 {a!r}")
            continue
        if "sorts_changed" in detail:
            d = detail["sorts_changed"]
            if d.get("added") or d.get("removed"):
                lines.append(f"种类 {d.get('name')}：{'新增' if d.get('added') else '删除'}")
            for k, (b, a) in (d.get("fields") or {}).items():
                lines.append(f"种类 {d.get('name')}：{k} 从 {b!r} 改成 {a!r}")
            continue
        if "terms_changed" in detail:
            d = detail["terms_changed"]
            if d.get("added") or d.get("removed"):
                lines.append(f"词条 {d.get('id')}：{'新增' if d.get('added') else '删除'}")
            for k, (b, a) in (d.get("fields") or {}).items():
                lines.append(f"词条 {d.get('id')}：{k} 从 {b!r} 改成 {a!r}")
            continue
        for k in kinds:
            if k in detail and isinstance(detail[k], list) and len(detail[k]) == 2:
                lines.append(f"{fid}：{k} 从 {detail[k][0]!r} 改成 {detail[k][1]!r}")
    return lines


def _evidence_expected_false(after: dict, affected: list[str],
                             added: list[str] | None = None, runner=None) -> dict:
    """六件之六：受影响公式的 expected=false 逐条列档（零条也如实记）。

    新增条文即改数学模型书（用户口径延伸）：每一条新增公式**至少一条反例**
    （expected=false）——缺反例即本件不 ok，新增不签。
    """
    if runner is not None:
        return runner(after, affected, added or [])
    sys.path.insert(0, str(PY))
    import witness as wit

    aff = set(affected)
    rows = [{"id": c.get("id"), "fact": c.get("fact"), "note": c.get("note", "")}
            for c in wit.load_cases_all(wit.WITNESS_DIR)
            if c.get("fact") in aff and c.get("expected") is False]
    have = {r["fact"] for r in rows}
    missing = [fid for fid in (added or []) if fid not in have]
    return {"ok": not missing, "rows": rows, "count": len(rows),
            "missing_added": missing}


def _evidence_tide_closure(before: dict, after: dict, deleted: list[str]) -> dict:
    """七件之七·潮汐闭合证明（仅删除类）：删一条即掀潮，下游引用必须逐条显式点名。

    口径（不另立语义，复用 tide_poc 的波及闭包）：
      · 下游面＝以被删条目为根，在 before 声明边（派生边＋公理上下文）上求正向消费者闭包；
      · 悬空面＝after 里仍引用被删条目的公式（派生边／公理上下文）与材料断言（derived_to）——
        悬空即点名，不许静默消失；任一处悬空＝闭合不过＝不落账（rollback）。
      · required＝本批有删除；非删除类不要求本件（ok 记 true，required 记 false）。
    纯求值，不改盘。
    """
    if not deleted:
        return {"ok": True, "required": False, "deleted": [], "downstream": [],
                "dangling": [], "reason": "本批无删除，第七件不要求"}
    sys.path.insert(0, str(PY))
    import tide_poc as tp

    edges: list[tuple[str, str]] = []
    for state in (before["facts"], after["facts"]):
        for fid, f in state.items():
            for a in f["axiom_context"]:
                edges.append((fid, a))
            for u in f["derived_from"]:
                edges.append((fid, u))
    saved = list(tp.EDGES)
    tp.EDGES[:] = edges
    try:
        downstream = sorted(tp.affect(set(deleted)))
    finally:
        tp.EDGES[:] = saved
    gone = set(deleted)
    dangling_facts = sorted(
        fid for fid, f in after["facts"].items()
        if (set(f["axiom_context"]) & gone) or (set(f["derived_from"]) & gone))
    dangling_claims = sorted(
        str(c.get("id")) for c in after.get("claims", [])
        if set(c.get("derived_to", [])) & gone)
    dangling = [f"公式 {fid}" for fid in dangling_facts] + \
               [f"材料断言 {cid}" for cid in dangling_claims]
    return {"ok": not dangling, "required": True, "deleted": sorted(gone),
            "downstream": downstream, "dangling": dangling,
            "reason": ("闭合：下游已点名、无悬空" if not dangling
                       else "闭合不过：删后仍有悬空引用——rollback，不落账")}


def build_evidence_pack(before: dict, after: dict, cls: dict | None = None,
                        policy: dict | None = None, *,
                        witness_runner=None, derive_runner=None,
                        lean_runner=None, lean_baseline=None,
                        rebases: list[dict] | None = None,
                        expected_false_runner=None) -> dict:
    """纯函数（除注入的现算器外）：证据包六件逐项现算；缺项即 missing 点名。

    返回 {tier, tier_name, disposition, changes, basis, evidence}；evidence.items 逐件带
    ok／明细，missing＝不 ok 的件名。签名走 sign_evidence（missing 非空即拒）。
    """
    pol = policy if policy is not None else load_policy()
    c = cls if cls is not None else classify(before, after, pol)
    affected = _evidence_affected(c["changes"])
    deleted = sorted(set(before["facts"]) - set(after["facts"]))
    added = sorted(set(after["facts"]) - set(before["facts"]))
    items = {
        "witness_bidirectional": (witness_runner(before, after, affected)
                                  if witness_runner is not None
                                  else _evidence_witness(before, after, affected)),
        "derive_counterexample": (derive_runner(after, affected)
                                  if derive_runner is not None
                                  else _evidence_derive(after, affected)),
        "lean_semantic": _evidence_lean(before, after, lean_baseline, lean_runner),
        "identity_wave": _evidence_identity(
            before, after, rebases if rebases is not None else _load_rebases()),
        "semantic_diff": {"ok": bool(_semantic_diff_lines(c["changes"])),
                          "lines": _semantic_diff_lines(c["changes"])},
        "expected_false": _evidence_expected_false(
            after, affected, added, runner=expected_false_runner),
        "tide_closure": _evidence_tide_closure(before, after, deleted),
    }
    missing = [k for k in EVIDENCE_ITEMS
               if not items[k].get("ok") and not
               (k == "tide_closure" and not items[k].get("required"))]
    evidence = {"items": items, "missing": missing,
                "digest": "ed:" + sha16(_canon(items))}
    survive = sorted(set(before["facts"]) & set(after["facts"]))
    basis = {
        "facts": len(after["facts"]),
        "identities_stable": sum(1 for fid in survive
                                 if before["facts"][fid]["identity"]
                                 == after["facts"][fid]["identity"]),
        "evidence_digest": evidence["digest"],
    }
    policy_meta = {"id": pol["policy"]["id"], "version": pol["_version"]}
    return {"policy": policy_meta, "tier": c["tier"], "tier_name": c["tier_name"],
            "disposition": c["disposition"], "basis": basis,
            # R130.3(6)：变更项带内容摘要（与包面 R130.1 同一个函数）——E1 证据签
            # 的已签事件落页账后，法源覆盖门按内容覆盖才认得住（非政策项修前只带
            # fact_id＋kinds ⇒ 页账形态签了也红）。旧事件（无摘要）在旧路形态仍走
            # live 规则，行为不变。
            "changes": [_hash_bearing_change(ch) for ch in c["changes"]],
            "evidence": evidence}


def _evidence_hash(policy_meta: dict, tier: str, disposition: str, basis: dict,
                   changes: list[dict], evidence_digest: str) -> str:
    body = {"policy": policy_meta, "tier": tier, "disposition": disposition,
            "basis": basis, "changes": changes, "evidence_digest": evidence_digest}
    return "ph:" + sha16(_canon(body))


def _last_evidence_baseline(events: list[dict], retracted: set[int]):
    """台账上最后一条未撤 evidence_signed 的 lean 降级数（无则 None）。"""
    for i in range(len(events) - 1, -1, -1):
        if i in retracted:
            continue
        ev = events[i]
        if ev.get("kind") != EVIDENCE_KIND:
            continue
        try:
            deg = ev["evidence"]["items"]["lean_semantic"]["degrade"]
        except (KeyError, TypeError):
            return None
        return deg if isinstance(deg, int) else None
    return None


def sign_evidence(before: dict, after: dict, policy: dict | None = None,
                  ledger_path: Path = DEFAULT_LEDGER, *,
                  witness_runner=None, derive_runner=None,
                  lean_runner=None, rebases: list[dict] | None = None,
                  expected_false_runner=None) -> dict:
    """内容类机器签：档位处置＝evidence → 证据包六件全过 → 追加 evidence_signed。

    非法情形一律拒签、零落账：政策不在场／档位未命中／处置非 evidence／
    六件任一不 ok（点名缺件）。绝不降级为 auto。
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
    if c["disposition"] != "evidence":
        return {"decision": "REFUSED",
                "reason": f"档位 {c['tier']} 处置 {c['disposition']}（政策：非内容类机器签）",
                "tier": c["tier"], "disposition": c["disposition"]}
    events, _bad = load_events(ledger_path)
    retracted, _src, _fail = _resolve_retractions(events)
    baseline = _last_evidence_baseline(events, retracted)
    packet = build_evidence_pack(before, after, c, pol,
                                 witness_runner=witness_runner,
                                 derive_runner=derive_runner,
                                 lean_runner=lean_runner, lean_baseline=baseline,
                                 rebases=rebases,
                                 expected_false_runner=expected_false_runner)
    missing = packet["evidence"]["missing"]
    if missing:
        return {"decision": "REFUSED",
                "reason": "证据包缺件（缺一不签，绝不降级为 auto）："
                          + "；".join(EVIDENCE_ITEM_LABELS[m] for m in missing),
                "tier": c["tier"], "disposition": c["disposition"],
                "missing": missing, "evidence": packet["evidence"]}
    prev = events[-1]["packet_hash"] if events else GENESIS
    ph = _evidence_hash(packet["policy"], packet["tier"], packet["disposition"],
                        packet["basis"], packet["changes"], packet["evidence"]["digest"])
    ev = {"kind": EVIDENCE_KIND, "policy": packet["policy"], "tier": packet["tier"],
          "disposition": packet["disposition"], "basis": packet["basis"],
          "changes": packet["changes"], "evidence": packet["evidence"],
          "prev": prev, "packet_hash": ph}
    _append_event(ledger_path, ev)
    return {"decision": "SIGNED", "event": ev, "packet": packet}


# ==========================================================================
# 四之三、代签授权（RUL sign-mandate）：人签一次范围，机器在范围内代签
# ==========================================================================
def _mandate_hash(body: dict) -> str:
    return "mh:" + sha16(_canon(body))


def _mandate_packet_hash(body: dict) -> str:
    return "mp:" + sha16(_canon(body))


def _valid_date(s: str) -> bool:
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return True
    except (TypeError, ValueError):
        return False


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _mandate_body_ok(line: dict) -> str | None:
    """授权状行体校验（不含链）：返回错话或 None。"""
    mid = line.get("mandate_id", "")
    if not (isinstance(mid, str) and re.fullmatch(r"m:[0-9a-f]{16}", mid)):
        return f"mandate_id 须形如 m:<16hex>，收到 {mid!r}"
    if line.get("event") not in MANDATE_EVENTS:
        return f"事件 {line.get('event')!r} 不在授权状闭集 {sorted(MANDATE_EVENTS)}"
    principal, delegate = line.get("principal"), line.get("delegate")
    if not (isinstance(principal, str) and principal.strip()):
        return "缺 principal（授权人）"
    if not (isinstance(delegate, str) and delegate.strip()):
        return "缺 delegate（代签者）"
    if principal.strip() == delegate.strip():
        return "principal 与 delegate 同名（自己不能给自己授权）"
    scope, signals = line.get("scope"), line.get("signals")
    if not (isinstance(scope, list) and scope):
        return "scope 为空（范围最小：空范围不许授权）"
    if not set(scope) <= MANDATE_TIERS:
        return f"scope 越闭集 {sorted(set(scope) - MANDATE_TIERS)}"
    if not (isinstance(signals, list) and signals):
        return "signals 为空（范围最小：空范围不许授权）"
    if not set(signals) <= SIGNALS:
        return f"signals 越闭集 {sorted(set(signals) - SIGNALS)}"
    axioms = line.get("axioms")
    if not (isinstance(axioms, list)
            and all(isinstance(a, str) and a.strip() for a in axioms)):
        return "axioms 须为字符串列表（D1 逐条点名；空列表表示不授权 D1）"
    if "D1" in scope and not axioms:
        return "scope 含 D1 但 axioms 为空（动公理必须逐条点名 axiom_id，不许写「全部」）"
    if any(a.strip().lower() in ("all", "全部", "所有", "*") for a in axioms):
        return "axioms 出现「全部／所有／*」（动公理必须逐条点名具体 axiom_id）"
    if not (_valid_date(line.get("from", "")) and _valid_date(line.get("to", ""))):
        return "from／to 须为 YYYY-MM-DD"
    if line["from"] > line["to"]:
        return "有效期倒置（from 晚于 to）"
    mu, used = line.get("max_uses"), line.get("used")
    if not (isinstance(mu, int) and not isinstance(mu, bool) and mu >= 1):
        return f"max_uses 须 ≥1 整数，收到 {mu!r}"
    if not (isinstance(used, int) and not isinstance(used, bool) and 0 <= used <= mu):
        return f"used 须 0..max_uses 内整数，收到 {used!r}"
    if not str(line.get("reason", "")).strip():
        return "缺 reason（授权必须写为什么）"
    if not (isinstance(line.get("packet_hash"), str)
            and re.fullmatch(r"mp:[0-9a-f]{16}", line["packet_hash"])):
        return "packet_hash 须形如 mp:<16hex>（授权状包哈希，供代签事件回溯）"
    if not (isinstance(line.get("prev"), str)
            and (line["prev"] == GENESIS
                 or re.fullmatch(r"mh:[0-9a-f]{16}", line["prev"]))):
        return "prev 须为链头（mh:<16hex> 或创世 16 个 0）"
    return None


def load_mandates(path: Path = DEFAULT_MANDATE_LEDGER) -> tuple[list[dict], list[str]]:
    """读授权状只追加账并验链；坏行进问题单，不静默跳过。"""
    if not path.exists():
        return [], []
    lines = path.read_text(encoding="utf-8").splitlines()
    out: list[dict] = []
    problems: list[str] = []
    prev = GENESIS
    seen_grant: dict[str, dict] = {}
    terminal: set[str] = set()
    for i, raw in enumerate(lines, start=1):
        if not raw.strip():
            continue
        try:
            line = json.loads(raw)
        except json.JSONDecodeError as e:
            problems.append(f"第 {i} 行读不了：{e}")
            continue
        if not isinstance(line, dict) or set(line) != MANDATE_KEYS:
            problems.append(f"第 {i} 行字段不合闭集（须恰为 {sorted(MANDATE_KEYS)}）")
            continue
        bad = _mandate_body_ok(line)
        if bad:
            problems.append(f"第 {i} 行 {line.get('mandate_id', '?')}：{bad}")
            continue
        body = {k: line[k] for k in MANDATE_KEYS if k != "hash"}
        if line.get("hash") != _mandate_hash(body):
            problems.append(f"第 {i} 行 hash 与重算不符（行被改或哈希伪造）")
            continue
        if line.get("prev") != prev:
            problems.append(f"第 {i} 行 prev 链断（对不上前一行 hash）")
            continue
        mid = line["mandate_id"]
        if line["event"] == "granted":
            if mid in seen_grant:
                problems.append(f"第 {i} 行 {mid} 重复 granted（授权状只能发一次）")
                continue
            seen_grant[mid] = line
        else:
            if mid not in seen_grant:
                problems.append(f"第 {i} 行 {mid} 无 granted 先行（撤销／到期须有授权状）")
                continue
            if mid in terminal:
                problems.append(f"第 {i} 行 {mid} 已有终止事件（撤销／到期只能一次）")
                continue
            g = seen_grant[mid]
            immutable = ("principal", "delegate", "scope", "signals", "axioms",
                         "from", "to", "max_uses")
            diff = [k for k in immutable if g[k] != line[k]]
            if diff:
                problems.append(f"第 {i} 行 {mid} 终止事件改了不可变字段 {diff}")
                continue
            terminal.add(mid)
        prev = line["hash"]
        out.append(line)
    return out, problems


def _append_mandate(path: Path, line: dict) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {k: line[k] for k in MANDATE_KEYS if k != "hash"}
    line = {**body, "hash": _mandate_hash(body)}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False, sort_keys=True) + "\n")
    return line


def mandate_state(mandates: list[dict], today: str | None = None) -> dict[str, dict]:
    """按账本现算每张授权状的状态：active／revoked／expired／invalid。"""
    today = today or _today()
    state: dict[str, dict] = {}
    for line in mandates:
        mid = line["mandate_id"]
        if line["event"] == "granted":
            state[mid] = {"id": mid, "grant": line, "status": "active",
                          "used": line["used"], "terminal": None}
        elif mid in state:
            state[mid]["terminal"] = line
            state[mid]["used"] = line["used"]
            state[mid]["status"] = ("revoked" if line["event"] == "revoked"
                                    else "expired")
    for mid, st in state.items():
        if st["status"] == "active" and today > st["grant"]["to"]:
            st["status"] = "expired"
        if st["status"] == "active" and today < st["grant"]["from"]:
            st["status"] = "not_yet"
    return state


def mandate_uses(events: list[dict], mandate_id: str,
                 retracted: set[int] | None = None) -> int:
    """按 signoffs 台账现算某授权状已用次数（未撤 delegated_signed 计数）。"""
    retracted = retracted or set()
    n = 0
    for i, ev in enumerate(events):
        if i in retracted or ev.get("kind") != DELEGATED_KIND:
            continue
        m = ev.get("mandate") or {}
        if isinstance(m, dict) and m.get("id") == mandate_id:
            n += 1
    return n


def _scan_mandate_packets(store: Path = DEFAULT_MANDATE_PACKET_STORE) -> dict[str, tuple[str, dict]]:
    out: dict[str, tuple[str, dict]] = {}
    if not store.is_dir():
        return out
    for path in sorted(store.glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if not isinstance(doc, dict):
            continue
        ph = doc.get("packet_hash")
        if not (isinstance(ph, str) and (ph.startswith("mp:")
                                        or doc.get("kind") in MANDATE_PACKET_KINDS)):
            continue
        out[ph] = (path.stem, doc)
    return out


def check_mandate_packet(doc: dict, tag: str, policy: dict | None = None) -> list[str]:
    """授权状包四查：字段闭集／哈希／政策版本／主体闭集。"""
    pol = policy if policy is not None else load_policy()
    problems: list[str] = []
    if set(doc) != MANDATE_PACKET_KEYS:
        return [f"授权状包 {tag} 字段不符闭集（多 {sorted(set(doc) - MANDATE_PACKET_KEYS)} "
                f"少 {sorted(MANDATE_PACKET_KEYS - set(doc))}）"]
    if doc.get("kind") not in MANDATE_PACKET_KINDS:
        problems.append(f"授权状包 {tag} kind 越闭集 {doc.get('kind')!r}")
    pref = doc.get("policy")
    if not (isinstance(pref, dict) and schema_for(pol, pref.get("version", "")) is not None):
        problems.append(f"授权状包 {tag} 政策版本不在现版／修订链")
    body = {k: doc[k] for k in MANDATE_PACKET_KEYS if k != "packet_hash"}
    if doc.get("packet_hash") != _mandate_packet_hash(body):
        problems.append(f"授权状包 {tag} packet_hash 与重算不符")
    bad = _mandate_body_ok({**{k: doc.get(k) for k in MANDATE_KEYS if k in doc},
                            "event": "granted", "used": 0, "prev": GENESIS,
                            "reason": doc.get("reason", "")})
    if bad:
        problems.append(f"授权状包 {tag} 主体不合规：{bad}")
    return problems


def build_mandate_packet(mandate_id: str, principal: str, delegate: str,
                         scope: list[str], signals: list[str], axioms: list[str],
                         from_: str, to: str, max_uses: int, reason: str,
                         policy: dict | None = None,
                         kind: str = "mandate") -> dict:
    pol = policy if policy is not None else load_policy()
    body = {"kind": kind, "mandate_id": mandate_id,
            "principal": str(principal).strip(), "delegate": str(delegate).strip(),
            "scope": list(scope), "signals": list(signals), "axioms": list(axioms),
            "from": from_, "to": to, "max_uses": int(max_uses),
            "reason": str(reason).strip(),
            "policy": {"id": pol["policy"]["id"], "version": pol["_version"]}}
    return {**body, "packet_hash": _mandate_packet_hash(body)}


def write_mandate_packet(packet: dict, policy: dict | None = None,
                         store: Path | None = None) -> Path:
    pol = policy if policy is not None else load_policy()
    d = store if store is not None else DEFAULT_MANDATE_PACKET_STORE
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{packet['mandate_id'].replace(':', '-')}-{packet['kind']}.json"
    path.write_text(json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8")
    return path


def _new_mandate_id(packet_body: dict) -> str:
    return "m:" + sha16(_canon(packet_body))


def grant_mandate(principal: str, delegate: str, scope: list[str], signals: list[str],
                  from_: str, to: str, max_uses: int, reason: str,
                  axioms: list[str] | None = None,
                  policy: dict | None = None,
                  ledger_path: Path = DEFAULT_MANDATE_LEDGER,
                  signoff_ledger: Path = DEFAULT_LEDGER,
                  packet_store: Path | None = None) -> dict:
    """人签一张范围授权状：先落授权状包与人签事件，再落 granted 行。"""
    try:
        pol = policy if policy is not None else load_policy()
    except PolicyError as e:
        return {"decision": "REFUSED", "reason": f"政策不在场或不合口径：{e}"}
    principal, delegate = str(principal).strip(), str(delegate).strip()
    axioms = list(axioms or [])
    if not principal:
        return {"decision": "REFUSED", "reason": "缺授权人（--by）"}
    if principal == delegate:
        return {"decision": "REFUSED", "reason": "自己不能给自己授权（principal＝delegate）"}
    if (signoff_page_read_enabled() and _is_default_old_ledger(signoff_ledger)
            and _is_default_mandate_ledger(ledger_path) and _page_root_configured()):
        # 页账读面（R115.4b）：授权状状态从页账＋授权状包还原，不读授权状旧账。
        from page_ledger import read as page_read  # noqa: PLC0415
        store_dir = packet_store if packet_store is not None else DEFAULT_MANDATE_PACKET_STORE
        mandates, mandate_problems = _page_mandate_rows(
            page_read.page_root(), pol, mandate_packet_dirs=(str(store_dir),))
    else:
        mandates, mandate_problems = load_mandates(ledger_path)
    if mandate_problems:
        return {"decision": "REFUSED",
                "reason": f"授权状账本已有坏行（先修账再授权）：{mandate_problems[0]}"}
    if any(m["delegate"] == principal for m in mandates if m["event"] == "granted"):
        return {"decision": "REFUSED",
                "reason": f"{principal} 是在册代签者（不许套娃：代签者不得再授权给第三方）"}
    if not str(reason).strip():
        return {"decision": "REFUSED", "reason": "缺理由（授权必须写为什么）"}
    if not scope:
        return {"decision": "REFUSED", "reason": "scope 为空（范围最小：空范围不许授权）"}
    if not signals:
        return {"decision": "REFUSED", "reason": "signals 为空（范围最小：空范围不许授权）"}
    if set(scope) - MANDATE_TIERS:
        return {"decision": "REFUSED",
                "reason": f"scope 越闭集：{sorted(set(scope) - MANDATE_TIERS)}"}
    if set(signals) - SIGNALS:
        return {"decision": "REFUSED",
                "reason": f"signals 越闭集：{sorted(set(signals) - SIGNALS)}"}
    if "D1" in scope and not axioms:
        return {"decision": "REFUSED",
                "reason": "scope 含 D1 但未逐条点名 axiom_id（动公理不许写「全部」）"}
    if any(a.strip().lower() in ("all", "全部", "所有", "*") for a in axioms):
        return {"decision": "REFUSED", "reason": "axioms 出现「全部／所有／*」（必须逐条点名）"}
    if not (_valid_date(from_) and _valid_date(to)) or from_ > to:
        return {"decision": "REFUSED", "reason": "有效期不合法（YYYY-MM-DD 且 from ≤ to）"}
    if not (isinstance(max_uses, int) and not isinstance(max_uses, bool) and max_uses >= 1):
        return {"decision": "REFUSED", "reason": "max_uses 须 ≥1 整数"}

    body_seed = {"principal": principal, "delegate": delegate, "scope": scope,
                 "signals": signals, "axioms": axioms, "from": from_, "to": to,
                 "max_uses": max_uses, "reason": reason,
                 "policy": {"id": pol["policy"]["id"], "version": pol["_version"]}}
    mid = _new_mandate_id(body_seed)
    packet = build_mandate_packet(mid, principal, delegate, scope, signals, axioms,
                                  from_, to, max_uses, reason, pol, kind="mandate")
    bad = check_mandate_packet(packet, mid, pol)
    if bad:
        return {"decision": "REFUSED", "reason": "授权状包不合规：" + "；".join(bad)}
    path = write_mandate_packet(packet, pol, packet_store)

    if signoff_page_only_enabled():
        prev = GENESIS            # 页-only：不发旧台账，链头不取（R115.2）
    else:
        events, _bad = load_events(signoff_ledger)
        prev = events[-1]["packet_hash"] if events else GENESIS
    human = {"kind": "human_signed",
             "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
             "packet_hash": packet["packet_hash"], "signer": principal,
             "reason": f"授权状人签：{delegate} 可在 {scope}／{signals} 内代签，"
                       f"{from_}～{to}，最多 {max_uses} 次；{reason}",
             "prev": prev}
    _append_event(signoff_ledger, human)

    if signoff_page_only_enabled():
        # 页-only：授权状状态在页（授权人签页＋包），授权状旧账不再写（R115.4b）。
        line = {"mandate_id": mid, "event": "granted", "principal": principal,
                "delegate": delegate, "scope": scope, "signals": signals,
                "axioms": axioms, "from": from_, "to": to, "max_uses": max_uses,
                "used": 0, "reason": reason, "packet_hash": packet["packet_hash"]}
        return {"decision": "GRANTED", "mandate": line, "packet": packet,
                "packet_path": str(path.relative_to(ROOT))
                if path.is_relative_to(ROOT) else str(path),
                "human_event": human}
    last = mandates[-1]["hash"] if mandates else GENESIS
    line = _append_mandate(ledger_path, {
        "mandate_id": mid, "event": "granted", "principal": principal,
        "delegate": delegate, "scope": scope, "signals": signals, "axioms": axioms,
        "from": from_, "to": to, "max_uses": max_uses, "used": 0,
        "reason": reason, "packet_hash": packet["packet_hash"],
        "prev": last, "hash": "",
    })
    return {"decision": "GRANTED", "mandate": line, "packet": packet,
            "packet_path": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
            "human_event": human}


def revoke_mandate(mandate_id: str, by: str, reason: str,
                   policy: dict | None = None,
                   ledger_path: Path = DEFAULT_MANDATE_LEDGER,
                   signoff_ledger: Path = DEFAULT_LEDGER,
                   packet_store: Path | None = None,
                   today: str | None = None) -> dict:
    """人签撤销一张授权状；撤销立即生效，delegate 无权自行撤销。"""
    try:
        pol = policy if policy is not None else load_policy()
    except PolicyError as e:
        return {"decision": "REFUSED", "reason": f"政策不在场或不合口径：{e}"}
    mandates, problems = load_mandates(ledger_path)
    if problems:
        return {"decision": "REFUSED", "reason": f"授权状账本已有坏行：{problems[0]}"}
    state = mandate_state(mandates, today)
    st = state.get(mandate_id)
    if st is None:
        return {"decision": "REFUSED", "reason": f"授权状 {mandate_id} 不在账"}
    if st["status"] != "active":
        return {"decision": "REFUSED",
                "reason": f"授权状 {mandate_id} 状态 {st['status']}，不能撤销"}
    g = st["grant"]
    by = str(by).strip()
    if by != g["principal"]:
        return {"decision": "REFUSED",
                "reason": f"只有 principal（{g['principal']}）能撤销；收到 {by!r}"}
    if not str(reason).strip():
        return {"decision": "REFUSED", "reason": "缺撤因（撤销必须写为什么）"}
    if (signoff_page_read_enabled() and _is_default_old_ledger(signoff_ledger)
            and _is_default_mandate_ledger(ledger_path) and _page_root_configured()):
        from page_ledger import read as page_read  # noqa: PLC0415
        store_dir = packet_store if packet_store is not None else DEFAULT_MANDATE_PACKET_STORE
        mandates, _mandate_problems = _page_mandate_rows(
            page_read.page_root(), pol, mandate_packet_dirs=(str(store_dir),))
        used = next((row["used"] for row in mandates
                     if row["mandate_id"] == mandate_id), 0)
    else:
        mandates, _problems = load_mandates(ledger_path)
        events, _bad = load_events(signoff_ledger)
        retracted, _src, _fail = _resolve_retractions(events)
        used = mandate_uses(events, mandate_id, retracted)
    packet = build_mandate_packet(mandate_id, g["principal"], g["delegate"],
                                  g["scope"], g["signals"], g["axioms"],
                                  g["from"], g["to"], g["max_uses"], reason,
                                  pol, kind="mandate_revoke")
    path = write_mandate_packet(packet, pol, packet_store)
    if signoff_page_only_enabled():
        prev = GENESIS            # 页-only：不发旧台账，链头不取（R115.2）
    else:
        prev = events[-1]["packet_hash"] if events else GENESIS
    human = {"kind": "human_signed",
             "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
             "packet_hash": packet["packet_hash"], "signer": g["principal"],
             "reason": f"撤销授权状 {mandate_id}（立即生效）：{reason}",
             "prev": prev}
    _append_event(signoff_ledger, human)
    if signoff_page_only_enabled():
        # 页-only：撤销状态在页（撤销人签页＋mandate_revoke 包），旧账不再写（R115.4b）。
        line = {"mandate_id": mandate_id, "event": "revoked",
                "principal": g["principal"], "delegate": g["delegate"],
                "scope": g["scope"], "signals": g["signals"], "axioms": g["axioms"],
                "from": g["from"], "to": g["to"], "max_uses": g["max_uses"],
                "used": used, "reason": reason, "packet_hash": g["packet_hash"]}
    else:
        last = mandates[-1]["hash"] if mandates else GENESIS
        line = _append_mandate(ledger_path, {
            "mandate_id": mandate_id, "event": "revoked", "principal": g["principal"],
            "delegate": g["delegate"], "scope": g["scope"], "signals": g["signals"],
            "axioms": g["axioms"], "from": g["from"], "to": g["to"],
            "max_uses": g["max_uses"], "used": used, "reason": reason,
            "packet_hash": g["packet_hash"], "prev": last, "hash": "",
        })
    return {"decision": "REVOKED", "mandate": line, "packet": packet,
            "packet_path": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)}


def _packet_signals(doc: dict) -> set[str]:
    raw = doc.get("signals")
    if isinstance(raw, dict):
        return {k for k, v in raw.items() if v}
    out: set[str] = set()
    for ch in doc.get("changes") or []:
        for kind in ch.get("kinds") or []:
            if kind in ("added",):
                out.add("facts_added")
            elif kind in ("removed",):
                out.add("facts_removed")
            elif kind in _KIND_TO_SIGNAL:
                out.add(_KIND_TO_SIGNAL[kind])
    return out


def _axiom_ids_in(doc: dict) -> set[str]:
    out: set[str] = set()
    for ch in doc.get("changes") or []:
        kinds = set(ch.get("kinds") or [])
        if kinds & {"axiom", "context"}:
            fid = ch.get("fact_id")
            if isinstance(fid, str) and fid:
                out.add(fid)
    return out


def check_evidence_packet_file(doc: dict, tag: str, policy: dict | None = None) -> list[str]:
    """内容类证据包四查：字段闭集／证据七件全 ok／摘要与哈希重算。"""
    pol = policy if policy is not None else load_policy()
    fields = {"policy", "tier", "tier_name", "disposition", "basis", "changes",
              "evidence", "packet_hash"}
    if set(doc) != fields:
        return [f"证据包 {tag} 字段不符闭集（多 {sorted(set(doc) - fields)} "
                f"少 {sorted(fields - set(doc))}）"]
    problems: list[str] = []
    pref = doc.get("policy")
    if not (isinstance(pref, dict) and schema_for(pol, pref.get("version", "")) is not None):
        problems.append(f"证据包 {tag} 政策版本不在现版／修订链")
    if doc.get("tier") not in evidence_tiers(pol):
        problems.append(f"证据包 {tag} 档位 {doc.get('tier')!r} 非 evidence 档")
    if doc.get("disposition") != "evidence":
        problems.append(f"证据包 {tag} disposition 非 evidence")
    evd = doc.get("evidence")
    if not (isinstance(evd, dict) and isinstance(evd.get("items"), dict)
            and set(evd["items"]) == set(EVIDENCE_ITEMS)):
        problems.append(f"证据包 {tag} 证据项不合 schema（须恰为七件）")
    else:
        if evd.get("missing"):
            problems.append(f"证据包 {tag} 有缺件：{evd['missing']}（缺一不签）")
        bad_items = [k for k in EVIDENCE_ITEMS
                     if not (isinstance(evd["items"][k], dict)
                             and evd["items"][k].get("ok"))]
        if bad_items:
            problems.append(f"证据包 {tag} 有件不 ok：{bad_items}（fail-closed）")
        if evd.get("digest") != "ed:" + sha16(_canon(evd["items"])):
            problems.append(f"证据包 {tag} 证据摘要与重算不符")
    digest = (evd or {}).get("digest") if isinstance(evd, dict) else None
    if not isinstance(digest, str) or doc.get("packet_hash") != _evidence_hash(
            doc.get("policy"), doc.get("tier"), doc.get("disposition"),
            doc.get("basis"), doc.get("changes"), digest):
        problems.append(f"证据包 {tag} packet_hash 与重算不符")
    return problems


def write_evidence_packet(packet: dict, name: str, policy: dict | None = None,
                          store: Path | None = None) -> Path:
    d = store if store is not None else DEFAULT_EVIDENCE_PACKET_STORE
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{name}.json"
    path.write_text(json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8")
    return path


def delegated_sign(packet_hash: str, mandate_id: str, actor: str, reason: str,
                   policy: dict | None = None,
                   ledger_path: Path = DEFAULT_LEDGER,
                   mandate_ledger: Path = DEFAULT_MANDATE_LEDGER,
                   packet_dir: Path | None = None,
                   evidence_packet_dir: Path | None = None,
                   today: str | None = None) -> dict:
    """范围授权代签：校验授权在期／未撤／包在范围内／四类禁区／内容类七件。"""
    try:
        pol = policy if policy is not None else load_policy()
    except PolicyError as e:
        return {"decision": "REFUSED", "reason": f"政策不在场或不合口径：{e}"}
    if not str(actor).strip():
        return {"decision": "REFUSED", "reason": "缺 actor（代签者必须署名）"}
    if not str(reason).strip():
        return {"decision": "REFUSED", "reason": "缺理由（代签也必须写为什么）"}
    if signoff_page_only_enabled():
        # 页-only 代签（R115.4b）：授权状状态从页账＋授权状包还原（不读授权状旧账）。
        from page_ledger import read as page_read  # noqa: PLC0415
        store_dir = (packet_dir if packet_dir is not None
                     else DEFAULT_MANDATE_PACKET_STORE)
        mandates, _mandate_problems = _page_mandate_rows(
            page_read.page_root(), pol, mandate_packet_dirs=(str(store_dir),))
    else:
        mandates, problems = load_mandates(mandate_ledger)
        if problems:
            return {"decision": "REFUSED",
                    "reason": f"授权状账本已有坏行（fail-closed）：{problems[0]}"}
    st = mandate_state(mandates, today).get(mandate_id)
    if st is None:
        return {"decision": "REFUSED", "reason": f"授权状 {mandate_id} 不在账"}
    if st["status"] != "active":
        return {"decision": "REFUSED",
                "reason": f"授权状 {mandate_id} 状态 {st['status']}（到期即失效／撤销立即生效）"}
    g = st["grant"]
    if str(actor).strip() != g["delegate"]:
        return {"decision": "REFUSED",
                "reason": f"actor {actor!r} 不是授权状点名 delegate（{g['delegate']}）"}
    if signoff_page_only_enabled() or (
            signoff_page_read_enabled() and _is_default_mandate_ledger(mandate_ledger)
            and _is_default_old_ledger(ledger_path) and _page_root_configured()):
        # R115.2：页账单源——一包一决与 used 都从页账行（kind 反查＋packet_hash）。
        from page_ledger import signoff_pages as _sp  # noqa: PLC0415
        pages = _page_signoff_pages(page_read.page_root(), pol)
        retracted_pids, _src, _fail = _sp.effective_retractions(pages, policy=pol)
        events = []
        for page in pages:
            if page.get("page_id") in retracted_pids:
                continue
            okind = _page_old_kind(page)
            ph = str((page.get("public") or {}).get("packet_hash") or "")
            if okind and ph:
                events.append({"kind": okind, "packet_hash": ph})
        used = next((row["used"] for row in mandates
                     if row["mandate_id"] == mandate_id), 0)
        retracted = set()  # 页账行已剔除生效撤单页——一包一决闸不需要再剔
    else:
        events, _bad = load_events(ledger_path)
        retracted, _src, _fail = _resolve_retractions(events)
        used = mandate_uses(events, mandate_id, retracted)
    if used >= g["max_uses"]:
        return {"decision": "REFUSED",
                "reason": f"授权状 {mandate_id} 已用满（{used}/{g['max_uses']}）"}

    # —— 四类禁区先于范围判定（写死，不可授权）——
    if packet_hash.startswith("mp:"):
        return {"decision": "REFUSED",
                "reason": "四类禁区：授权状本身永不代签（grant／revoke 只能人签）"}
    store = packet_dir if packet_dir is not None else packet_store(pol)
    ev_store = evidence_packet_dir if evidence_packet_dir is not None else DEFAULT_EVIDENCE_PACKET_STORE
    packets = _scan_packets(store)
    ev_packets = _scan_packets(ev_store)
    mandate_packets = _scan_mandate_packets()
    if packet_hash in mandate_packets or packet_hash in packets and \
            (packets[packet_hash][1].get("kind") in MANDATE_PACKET_KINDS):
        return {"decision": "REFUSED",
                "reason": "四类禁区：授权状本身永不代签（grant／revoke 只能人签）"}
    if packet_hash not in packets and packet_hash not in ev_packets:
        return {"decision": "REFUSED",
                "reason": f"packet_hash {packet_hash} 不在包仓／证据包仓（先产包）"}
    is_evidence = packet_hash in ev_packets
    tag, doc = ev_packets[packet_hash] if is_evidence else packets[packet_hash]
    if is_evidence:
        evd0 = doc.get("evidence") or {}
        miss0 = list(evd0.get("missing") or [])
        if not miss0 and isinstance(evd0.get("items"), dict):
            miss0 = [k for k in EVIDENCE_ITEMS
                     if not (isinstance(evd0["items"].get(k), dict)
                             and evd0["items"][k].get("ok"))]
        if miss0:
            return {"decision": "REFUSED",
                    "reason": "证据包缺件（缺一不签，绝不降级为普通签）："
                              + "；".join(EVIDENCE_ITEM_LABELS.get(m, m) for m in miss0),
                    "missing": miss0}
        bad = check_evidence_packet_file(doc, tag, pol)
    else:
        bad = check_packet_file(doc, tag, pol)
    if bad:
        return {"decision": "REFUSED", "reason": f"包 {tag} 四查红：{'；'.join(bad[:3])}"}
    if doc.get("kind") in ("retract", "mandate_revoke") or doc.get("kind") == "mandate":
        return {"decision": "REFUSED",
                "reason": "四类禁区：授权状／撤销／撤单永不代签"}

    tier = doc.get("tier")
    if tier not in g["scope"]:
        return {"decision": "REFUSED",
                "reason": f"越界：包档 {tier!r} 不在授权范围 {g['scope']}（范围外一律拒签）"}
    sigs = _packet_signals(doc)
    out_scope = sorted(sigs - set(g["signals"]))
    if out_scope:
        return {"decision": "REFUSED",
                "reason": f"越界：信号 {out_scope} 不在授权范围 {g['signals']}"}
    axiom_ids = _axiom_ids_in(doc)
    if sigs & {"axioms_changed", "contexts_changed"}:
        unnamed = sorted(axiom_ids - set(g["axioms"]))
        if unnamed:
            return {"decision": "REFUSED",
                    "reason": f"四类禁区：动公理未逐条点名 {unnamed}"
                              f"（授权状 axioms={g['axioms']}；不许写「全部」）"}
    if "D1" in g["scope"] and tier == "D1" and not g["axioms"]:
        return {"decision": "REFUSED",
                "reason": "四类禁区：D1 未逐条点名 axiom_id"}

    evd = None
    if tier in evidence_tiers(pol):
        if not is_evidence:
            return {"decision": "REFUSED",
                    "reason": f"内容类 {tier} 代签必须走证据包（七件全过），"
                              f"收到非证据包 {tag}"}
        evd = doc.get("evidence")
        if not evd or evd.get("missing"):
            missing = (evd or {}).get("missing") or list(EVIDENCE_ITEMS)
            return {"decision": "REFUSED",
                    "reason": "证据包缺件（缺一不签，绝不降级为普通签）："
                              + "；".join(EVIDENCE_ITEM_LABELS.get(m, m) for m in missing),
                    "missing": missing}
    elif is_evidence:
        return {"decision": "REFUSED",
                "reason": f"证据包档位 {tier} 非内容类（证据签只对 E1／E2）"}

    for j, ev in enumerate(events):
        if j in retracted:
            continue
        if ev.get("kind") in (HUMAN_KINDS | {EVIDENCE_KIND, DELEGATED_KIND}) \
                and ev.get("packet_hash") == packet_hash:
            return {"decision": "REFUSED",
                    "reason": f"包 {tag} 已有 {ev.get('kind')} 事件（一包一决，不改口）"}
    if signoff_page_only_enabled():
        prev = GENESIS            # 页-only：不发旧台账，链头不取（R115.2）
    elif signoff_page_read_enabled():
        old_events, _bad = load_events(ledger_path)   # 双写过渡：接旧台账链（写面必需）
        prev = old_events[-1]["packet_hash"] if old_events else GENESIS
    else:
        prev = events[-1]["packet_hash"] if events else GENESIS
    ev = {"kind": DELEGATED_KIND,
          "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
          "tier": tier, "disposition": doc.get("disposition"),
          "basis": doc.get("basis"), "changes": doc.get("changes"),
          "prev": prev, "packet_hash": packet_hash, "mandate_id": mandate_id,
          "mandate": {"id": mandate_id, "packet_hash": g.get("packet_hash", ""),
                      "principal": g["principal"], "delegate": g["delegate"]},
          "actor": str(actor).strip(), "reason": str(reason).strip()}
    if evd is not None:
        ev["evidence"] = evd
    _append_event(ledger_path, ev)
    return {"decision": "SIGNED", "event": ev, "status": "evidenced",
            "used": used + 1, "max_uses": g["max_uses"]}


def format_mandate_line(mandates: list[dict] | None = None,
                        events: list[dict] | None = None,
                        today: str | None = None) -> str:
    """常驻黄提醒：几张有效代签授权、覆盖哪些档位、何时到期（不阻塞）。"""
    if mandates is None:
        mandates, _p = load_mandates()
    if events is None:
        events, _b = load_events(DEFAULT_LEDGER)
    retracted, _s, _f = _resolve_retractions(events)
    state = mandate_state(mandates, today)
    active = [st for st in state.values() if st["status"] == "active"]
    if not active:
        return "⚠ 代签授权 0 张有效——机器无代签权（人签一次授权才开）"
    parts = []
    for st in sorted(active, key=lambda x: x["id"]):
        g = st["grant"]
        used = mandate_uses(events, st["id"], retracted)
        parts.append(f"{st['id']}：{g['delegate']} 可代 {'/'.join(g['scope'])}，"
                     f"至 {g['to']}，已用 {used}/{g['max_uses']}")
    return f"⚠ 代签授权 {len(active)} 张有效（{'；'.join(parts)}）——代签者只在你授权的范围内说话"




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


def scan_packets(packet_dir: Path) -> dict[str, tuple[str, dict]]:
    """包仓扫描的**公开入口**（R145-D⑤）：{packet_hash: (tag, doc)}。

    为什么要有它：包仓的机器可读面不该逼外人调下划线函数（lawcov 取包清单、
    外部对账工具同用这一入口）；扫描只读文件与键面，四查仍归 check_packet_file
    ／check_evidence_packet_file（各查各的 schema）。
    """
    return _scan_packets(packet_dir)


def _parse_disposition(arg: str) -> tuple[dict, str | None]:
    """--neighbor "<fid>:<action>[:<why>]" → ({fid, action, why}, 错话)。why 可含冒号。"""
    parts = arg.split(":", 2)
    if len(parts) < 2 or not parts[0].strip() or not parts[1].strip():
        return {}, (f"处置格式须为 <fid>:<action>[:<why>]，收到 {arg!r}")
    entry = {"fid": parts[0].strip(), "action": parts[1].strip(),
             "why": parts[2].strip() if len(parts) > 2 else ""}
    return entry, None


def _hot_entries(entries: list[dict], topk: int, floor: float) -> dict[str, dict]:
    """近邻清单前 topk 名（相对口径）：{fid: entry}；第一名低于保底线即空集。

    不按绝对分数当触发器——分数尺度随相似度器换装而变，排名才稳（RUL probe-trigger-relative）。
    """
    ranked = [e for e in entries
              if isinstance(e.get("sim"), (int, float)) and not isinstance(e.get("sim"), bool)]
    ranked.sort(key=lambda e: -float(e["sim"]))
    if not ranked or float(ranked[0]["sim"]) < floor:
        return {}
    return {e["fid"]: e for e in ranked[:topk]}


def _listed_entries(nb: dict) -> dict[str, dict]:
    """包内近邻清单（机器 topk 面）里的全部条目：{fid: entry}——自愿处置只许引用这里。"""
    out: dict[str, dict] = {}
    for row in nb.get("by_fact", []):
        for e in row.get("entries", []):
            if isinstance(e, dict) and e.get("fid"):
                out.setdefault(e["fid"], e)
    return out


def _why_floor(why: str, pol: dict, symbol_names: set[str] | None = None,
               term_names: set[str] | None = None) -> bool:
    """distinct 处置理由的地板检查：含符号表内符号名、词册词条或政策结构词之一。

    防纯空话（「就是不一样」过不了），不是质量检查——理由写得好不好归人。
    symbol_names／term_names 可传入本次调用已装载的纯读面，避免逐条重复读盘。
    """
    if not why.strip():
        return False
    sys.path.insert(0, str(PY))
    import probe
    if symbol_names is None:
        symbol_names = probe.load_symbol_names()
    for name in symbol_names:
        if name and name in why:
            return True
    if term_names is None:
        _alias2cn, term_names = probe.load_terms()
    for name in term_names:
        if len(name) >= 2 and name in why:
            return True
    return any(w in why for w in pol["neighbors"]["structural_words"])



def _deterministic_eyes(eyes_mod, policy: dict | None = None):
    """审计/收签的重算面：只开确定性眼（定排者＋deterministic 提名者）。

    锚定眼（LLM）不参与现场重算——它按录音对表（RUL eye-socket：deterministic 眼现场
    重算、anchored 眼读录音）。否则每跑一次复核就多一套现场提名，热集不可复现。
    policy 可传入本次 check 已装载的纯读政策；每次仍新建独立 EyesSession，绝不跨事件
    复用 session（其 state 会记录缺席／拒用，且带粘滞性）。
    """
    epol = policy if policy is not None else eyes_mod.load_policy()
    ids = [epol["policy"]["ranker"]]
    for eid in epol["policy"]["nominators"]:
        row = eyes_mod.REGISTRY.get(eid)
        if row is not None and row.determinism == "deterministic":
            ids.append(eid)
    return eyes_mod.EyesSession(epol, ids)


def _recompute_neighbors(doc: dict, pol: dict, face: dict | None = None,
                         snap: dict | None = None,
                         session=None, symbol_names: set[str] | None = None,
                         term_data=None) -> dict[str, dict]:
    """注入防线的现算面：对包内动血条目，按当前语料世界重跑 probe 漏斗＋眼睛面。

    snap 缺省＝盘上模型书现读（含动血条目的当前身：表达式／标签／人话／断言）；
    face 缺省＝由 snap 造面并排除包内动血条目（防跟自己当近邻）；夹具两者皆可注入；
    session 缺省＝按 eye-policy 开默认军（夹具可注入）。symbol_names／term_data 可传入
    本次调用已装载的纯读面。返回与包内 neighbors.by_fact 同构的
    {fact_id: {"entries":…, "hot":…, "nominations":…}}。
    """
    sys.path.insert(0, str(PY))
    import eyes as eyes_mod
    import probe

    if session is None:
        session = eyes_mod.open_eyes()
    excl = _blood_fids(doc)
    if snap is None:
        snap = repo_snapshot()
    if face is None:
        face = _neighbors_face_from(snap, exclude=frozenset(excl), term_data=term_data)
    if symbol_names is None:
        symbol_names = probe.load_symbol_names()
    sym_names = symbol_names
    topk = int(pol["neighbors"]["topk"])
    out: dict[str, dict] = {}
    for fid in excl:
        cur = snap["facts"].get(fid)
        if cur is None:
            out[fid] = {"entries": [], "hot": [], "nominations": []}
            continue
        texts = sorted(c["text"] for c in snap["claims"]
                       if fid in c.get("derived_to", []))
        parts = {"label": cur["label"], "gloss": cur["gloss"],
                 "claim": texts[0] if texts else ""}
        text = probe.corpus_text(cur["label"], cur["gloss"], texts)
        res = probe.probe_one(cur["expression"], text, face, topk, sym_names,
                              session=session, parts=parts)
        out[fid] = {"entries": res["merged"], "hot": res["hot"],
                    "nominations": res["nominations"]}
    return out


def _packet_hot(nb: dict, pol: dict) -> dict[str, dict]:
    """包内近邻节的热集（eye 面：row.hot；老形包退 [neighbors] 相对口径）。{fid: entry}。"""
    hot: dict[str, dict] = {}
    for row in nb.get("by_fact", []):
        entries = row.get("entries", [])
        if isinstance(row.get("hot"), list) and row["hot"]:
            for h in row["hot"]:
                if isinstance(h, dict) and h.get("fid"):
                    hot[h["fid"]] = h
        else:
            hot.update(_hot_entries(entries, int(pol["neighbors"]["hot_topk"]),
                                    float(pol["neighbors"]["floor_sim"])))
    return hot


def _dup_now(doc: dict, snap: dict, face: dict) -> dict[str, list[str]]:
    """红线六用：包内动血条目而今 L1/L2 现判重的对点名（后来真重了）。"""
    sys.path.insert(0, str(PY))
    import probe

    out: dict[str, list[str]] = {}
    for fid in _blood_fids(doc):
        expr = snap["facts"].get(fid, {}).get("expression")
        if not expr:
            continue
        tier, canon = probe.tp.canonical(expr)
        if tier != "alpha_normalized":
            continue
        _t, cf = probe.tp.canon_free(expr)
        hits = []
        for o, f in face["by_fid"].items():
            if o == fid or f["canon"] is None:
                continue
            if f["canon"] == canon or (cf is not None and f["canon_free"] == cf):
                hits.append(o)
        if hits:
            out[fid] = sorted(hits)
    return out


def sign_packet(packet_hash: str, by: str, reason: str,
                kind: str = "human_signed",
                dispositions: list[dict] | None = None,
                ledger_path: Path = DEFAULT_LEDGER,
                policy: dict | None = None,
                packet_dir: Path | None = None,
                face: dict | None = None,
                snap: dict | None = None) -> dict:
    """人签（human_signed）／驳（signoff_rejected）一个 D1 签核包，落台账一行。

    拒签一律零落账：包不在仓／包四查红／档位处置非 packet（auto 机器自签、
    ruling 走裁定，不对口）／同包已有签/驳事件（一包一决）／缺签名人／驳缺理由。
    事件无时间戳无随机：{kind, policy{id,version}, packet_hash, signer, reason[, neighbors], prev}。

    近邻处置事务（RUL probe-layers §三，只对现版政策的 sign）：
      一、注入防线——包内近邻节由机器现算注入，签名时重算对表：stored 热集 ∪ 现算
          热集（sim ≥ 政策阈值）内的 fid 逐条须带 --neighbor 处置，缺任一即拒签
          （拒签带待补清单 pending：fid＋出处包内/现算——补齐即重签，机器全量重验
          免人工重推）；处置引用热集之外的 fid 即拒签（塞假清单／漏报都被热集对表顶回）；
      二、三值后果——withdraw：事务中断，落 signoff_blocked_neighbor（提示先撤草稿）；
          escalate：落 neighbor_escalated，包转待人裁（gates 不红、stats 报数）；
          distinct：why 必填非空且过地板检查（符号名／词条／结构词之一），
          处置全文进 human_signed 事件；驳回（reject）不带处置。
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
    disps = [dict(d) for d in (dispositions or [])]
    if disps and kind != "human_signed":
        return {"decision": "REFUSED", "reason": "驳包（reject）不带近邻处置——先驳再说"}
    for d in disps:
        if d.get("action") not in NEIGHBOR_ACTIONS:
            return {"decision": "REFUSED",
                    "reason": f"处置三值闭集外：{d.get('action')!r}"
                              f"（{sorted(NEIGHBOR_ACTIONS)}，政策 [neighbors].actions）"}
        if d.get("action") == "distinct" and not _why_floor(d.get("why", ""), pol):
            return {"decision": "REFUSED",
                    "reason": f"distinct 处置缺理由或纯空话：{d.get('fid')}——why 须含"
                              f"符号表内符号名、词册词条或政策结构词之一"}
    store = packet_dir if packet_dir is not None else packet_store(pol)
    packets = _scan_packets(store)
    if packet_hash not in packets:
        return {"decision": "REFUSED",
                "reason": f"packet_hash {packet_hash} 不在包仓（先经 intake --write 产包）"}
    tag, doc = packets[packet_hash]
    if doc.get("kind") in MANDATE_PACKET_KINDS or packet_hash.startswith("mp:"):
        return {"decision": "REFUSED",
                "reason": "授权状包不走模型书人签流：grant／revoke 只能经 mandate grant／revoke 人签"}
    bad = check_packet_file(doc, tag, pol)
    if bad:
        return {"decision": "REFUSED", "reason": f"包 {tag} 四查红：{'；'.join(bad[:3])}"}
    ptiers = packet_tiers(pol)
    if doc.get("tier") not in ptiers:
        if doc.get("tier") in evidence_tiers(pol):
            return {"decision": "REFUSED",
                    "reason": f"内容类包（档 {doc.get('tier')}）缺证据也不许人签绕过："
                              f"七件齐才签（RUL sign-mandate §四）"}
        return {"decision": "REFUSED",
                "reason": f"包档 {doc.get('tier')!r} 处置非 packet"
                          f"（收签流只对 {sorted(ptiers)} 档；auto 机器自签、ruling 走裁定）"}
    if signoff_page_read_enabled():
        # 页账读面（R102.1）：一包一决闸**只认页账生效集**——不读旧台账、不并读
        # （影子期「两面取并」的回退口径已删：页账缺席＝页账没说，不当作没决）。
        decided = dict(_page_human_decided(ledger_path))
        old_kind = decided.get(packet_hash)
        if old_kind is not None:
            return {"decision": "REFUSED",
                    "reason": f"包 {tag} 已有 {old_kind} 事件（一包一决，不改口；"
                              f"要翻案先 retract 该事件）"}
        # prev（新事件的旧台账链头）：只写页形态不发旧台账 ⇒ 不读旧链（取 GENESIS）；
        # 双写形态仍要接旧台账链 ⇒ 读链头属**写面必需**（与 gate 双写开库同类），
        # 生产目标态（页-only）无此开法。
        if signoff_page_only_enabled():
            prev = GENESIS
        else:
            events, _bad_lines = load_events(ledger_path)
            prev = events[-1]["packet_hash"] if events else GENESIS
    else:
        events, _bad_lines = load_events(ledger_path)
        retracted, _rsrc, _rfail = _resolve_retractions(events)
        for j, ev in enumerate(events):
            if j in retracted:
                continue        # 已撤裁决不算数——误签正路：撤了再签（撤后重签合法）
            if (ev.get("kind") in HUMAN_KINDS and ev.get("packet_hash") == packet_hash):
                return {"decision": "REFUSED",
                        "reason": f"包 {tag} 已有 {ev.get('kind')} 事件（一包一决，不改口；"
                                  f"要翻案先 retract 该事件）"}
        prev = events[-1]["packet_hash"] if events else GENESIS

    # —— 近邻处置事务（只对现版政策的包；修订链上老包按其口径签，无近邻面）——
    nb = doc.get("neighbors")
    if (isinstance(nb, dict) and nb.get("sim") is not None
            and doc["policy"].get("version") == pol["_version"]):
        stored_hot = _packet_hot(nb, pol)
        import eyes as eyes_mod  # noqa: PLC0415  重算只用确定性眼（锚定眼按录音对表）
        recomputed = _recompute_neighbors(doc, pol, face=face, snap=snap,
                                          session=_deterministic_eyes(eyes_mod))
        recomputed_hot: dict[str, dict] = {}
        for _fid, row in recomputed.items():
            for fid, h in {h.get("fid"): h for h in row.get("hot", [])
                           if isinstance(h, dict) and h.get("fid")}.items():
                recomputed_hot[fid] = h
        required = sorted(set(stored_hot) | set(recomputed_hot))
        allowed = set(_listed_entries(nb))
        for row in nb.get("by_fact", []):
            allowed |= {n["fid"] for n in row.get("nominations", [])
                        if isinstance(n, dict) and n.get("fid")}
        for row in recomputed.values():
            allowed |= {e["fid"] for e in row.get("entries", [])
                        if isinstance(e, dict) and e.get("fid")}
            allowed |= {n["fid"] for n in row.get("nominations", [])
                        if isinstance(n, dict) and n.get("fid")}
        given = {d["fid"]: d for d in disps}
        unknown = sorted(set(given) - allowed)
        if unknown:
            return {"decision": "REFUSED",
                    "reason": f"处置引用了近邻清单之外的条目：{'、'.join(unknown)}"
                              f"（自愿只许引用机器 top{pol['neighbors']['topk']} 清单，"
                              f"能自愿不能自编对象）"}
        missing = [f for f in required if f not in given]
        if missing:
            hint = ""
            if set(stored_hot) != set(recomputed_hot):
                hint = ("（注入防线：包内热集与现算热集不等——塞假／漏报／语料已变，"
                        "重产包或补处置后再签）")
            return {"decision": "REFUSED",
                    "reason": f"包 {tag} 热集（定排者前 {pol['neighbors']['hot_topk']} 名"
                              f"∪追加提名）缺处置：{'、'.join(missing)}{hint}"
                              f"——补齐即重签（机器全量重验，免人工重推）",
                    "pending": [{"fid": f,
                                 "src": "包内热集" if f in stored_hot else "现算热集"}
                                for f in missing]}
        voluntary = [d for d in disps if d["fid"] not in set(required)]
        bad_vol = [d for d in voluntary if d["action"] != "distinct"]
        if bad_vol:
            return {"decision": "REFUSED",
                    "reason": f"自愿处置只收 distinct（{bad_vol[0]['fid']} 用了 "
                              f"{bad_vol[0]['action']}）——withdraw／escalate 只对热集条目"}
        # 三值后果（按首现序判定：withdraw 最先即中断）
        for d in disps:
            if d["action"] == "withdraw":
                ev = {"kind": "signoff_blocked_neighbor",
                      "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
                      "packet_hash": packet_hash, "signer": str(by).strip(),
                      "reason": str(reason).strip(), "prev": prev,
                      "neighbors": [_strip_when(d)]}
                _append_event(ledger_path, ev)
                return {"decision": "BLOCKED", "event": ev,
                        "reason": f"近邻 {d['fid']} 处置 withdraw：事务中断——先撤草稿"
                                  f"（未写盘删草稿；已写盘走裁定回退），事件已留痕"}
        escalations = [d for d in disps if d["action"] == "escalate"]
        if escalations:
            ev = {"kind": "neighbor_escalated",
                  "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
                  "packet_hash": packet_hash, "signer": str(by).strip(),
                  "reason": str(reason).strip(), "prev": prev,
                  "neighbors": [_strip_when(d) for d in escalations]}
            _append_event(ledger_path, ev)
            return {"decision": "ESCALATED", "event": ev,
                    "reason": "近邻处置 escalate：包转待人裁（gates 不红，stats 报数）——"
                              f"待人裁条目 {'、'.join(d['fid'] for d in escalations)}"}
        ev = {"kind": kind,
              "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
              "packet_hash": packet_hash, "signer": str(by).strip(),
              "reason": str(reason).strip(), "prev": prev}
        hot_disps = [d for d in disps if d["fid"] in set(required)]
        if hot_disps:
            ev["neighbors"] = [_strip_when(d) for d in hot_disps]
        _append_event(ledger_path, ev)
        out = {"decision": "SIGNED", "event": ev}
        if voluntary:
            packet_listed = set(_listed_entries(nb))
            off_record = sorted(d["fid"] for d in voluntary
                                if d["fid"] not in packet_listed)
            vev = {"kind": VOLUNTARY_KIND,
                   "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
                   "packet_hash": packet_hash, "signer": str(by).strip(),
                   "reason": str(reason).strip(), "prev": packet_hash,
                   "neighbors": [_strip_when(d) for d in voluntary]}
            _append_event(ledger_path, vev)
            out["voluntary_event"] = vev
            if off_record:
                # 验单两侧口径：签侧放行（包内∪现算）、审计只认包内记录清单——
                # 包外自愿行会被红线六红，正路＝撤（retract）或下次免自愿。
                out["voluntary_off_record"] = off_record
        return out

    ev = {"kind": kind,
          "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
          "packet_hash": packet_hash, "signer": str(by).strip(),
          "reason": str(reason).strip(), "prev": prev}
    _append_event(ledger_path, ev)
    return {"decision": "SIGNED" if kind == "human_signed" else "REJECTED", "event": ev}


# ==========================================================================
# 五之二、活页账双写与读分流（page-ledger-v2 波三 E 席；缺省全 off——旗 off 旧路径一字不变）
#   SIH_SIGNOFF_PAGE_LEDGER ∈ {1,on,true} → 双写：每落一行签收台账，同事件发一张签收页
#     （页根＝SIH_LEDGER_HOME；批键＝batch:signoff:<本事件行指纹>——一次签收事件一批＝
#     单页批，发页后即时收口（close_batch 建清单）；W5 批起不再用 batch:shadow:<会话/pid>
#     〔那个批号无界且永不收口，48 小时后被判 pending 过期红〕；与 gate/lease/taskbook
#     适配器同根同账、同一张 DAG）。归因（回炉口径，2026-12-03）：
#     机器事件（process/auto/evidence）by="signoff"（不记人名下）；delegated actor=d →
#     by=d on_behalf_of=moc；实时 human/rejected/retract 的 ZCode/别名机器代录形状
#     fail-closed 拒写（不落人签页——只有 legacy 迁移可带回填依据）；其余形状
#     fail-closed 拒写（报错不静默）。
#   SIH_SIGNOFF_PAGE_READ ∈ {1,on,true} → 读分流：sign 的一包一决闸改读页账生效集
#     （页账缺席/空回退旧台账——仅影子期；页 verifier 见 page_ledger.signoff_pages）。
#   GRA-14 钩子缺省仍走旧 check（gates.py 一字未动）；影子零差证据用 page_shadow_reconcile
#     显式跑，零差后翻读面。不在 v2 自动签——auto/evidence 页只在旧面落行时镜像。
# ==========================================================================
SIGNOFF_PAGE_FLAG_ENV = "SIH_SIGNOFF_PAGE_LEDGER"
SIGNOFF_PAGE_READ_ENV = "SIH_SIGNOFF_PAGE_READ"
_SIGNOFF_PAGE_ENABLE = ("1", "on", "true")


def signoff_page_enabled(environ=None) -> bool:
    """签收流双写开否——判据走**唯一求值点** `page_ledger.policy.resolve_mode()`（R97.2）。

    旧口径（读 SIH_SIGNOFF_PAGE_LEDGER 环境变量）已作废；旧旗仍在环境里 ⇒ 求值点红停。
    缺省（法源段缺席）＝今天的行为：只写旧台账（不双写）。
    """
    from page_ledger.policy import resolve_mode  # noqa: PLC0415 晚加载：避免装载期循环
    return resolve_mode(environ=environ)["write_mode"] == "dual_write"


def signoff_page_write_enabled(environ=None) -> bool:
    """签收流页写开否（双写**或**只写页，R98.5）——前置校验／配对护栏的判据。"""
    from page_ledger.policy import resolve_mode  # noqa: PLC0415 晚加载：避免装载期循环
    return resolve_mode(environ=environ)["write_mode"] in ("dual_write", "page_ledger_only")


def signoff_page_only_enabled(environ=None) -> bool:
    """签收流只写页（不开旧台账）开否——R98.5；写入口据此跳过 NDJSON 追加。"""
    from page_ledger.policy import resolve_mode  # noqa: PLC0415 晚加载：避免装载期循环
    return resolve_mode(environ=environ)["write_mode"] == "page_ledger_only"



def signed_events_for_coverage() -> tuple[list[dict], list[str]]:
    """签收流里的**已签事件**（按当前读面）——法源覆盖门（py/lawcov.py）读它（R130.2）。

    读面**不另写第二个读者**：页账形态（read_mode=page_ledger）⇒ 读页账生效集；
    旧路形态 ⇒ 读仓内旧签收台账。两种形态同语义：
      · 已签三 kind（human_signed／evidence_signed／delegated_signed）；
      · **撤单照旧不算覆盖**（撤掉的签收页不进生效集）。
    返回 (事件列表, 红单)。每个事件带 kind／packet_hash／source（页态下 source＝页 source）。
    """
    from page_ledger import signoff_pages as _sp  # noqa: PLC0415
    page_face = signoff_page_read_enabled() and _is_default_old_ledger(DEFAULT_LEDGER)
    out: list[dict] = []
    if page_face:
        if not _page_root_configured():
            # 页账形态却拿不到页根 ⇒ 明报红（**不退旧面**：旧台账已封存）。
            return [], ["页账形态下无页根可读（SIH_LEDGER_HOME 未设）——不退旧面"]
        # 页模型校验要的是**账本政策件**（core/law/ledger-policy.toml 的 [page] 段），
        # 不是签收政策件（signoff-policy.toml 无 [page] 段）——与 _check_from_pages
        # 同一根因（R130.3(3)：工作副本演练实抓——真页账里有撤单页 ⇒ 撤单解析
        # fail-closed 红「政策件缺 [page] 段」，覆盖门误报失败关闭）。
        from page_ledger.policy import load_policy as _page_policy_load  # noqa: PLC0415
        ledger_policy = _page_policy_load()
        root = page_read_page_root(ledger_policy)
        pages = _page_signoff_pages(root, ledger_policy)
        decisions, failed = _sp.effective_decisions(pages, ledger_policy)
        if failed:
            return [], [f"页账撤单解析有红（fail-closed）：{next(iter(failed.values()))}"]
        # R130.3(7)：E1 证据事件（机器证据签）的 changes 不进页 public——原文位在
        # 页根本机索引 ops（R115.4a「只写页形态原文以 ops 为准」）。按 page_id 恢复
        # changes，覆盖门按内容才认得住证据签；人签页原文本就不带 changes ⇒ 恢复为
        # 空，仍由包仓权威面补齐（现状不变）。原文位读红 ⇒ 明报红（fail-closed）。
        ops_by_page: dict[str, dict] = {}
        index_path = root / "index.sqlite"
        if index_path.is_file():
            from page_ledger.errors import PageLedgerError  # noqa: PLC0415
            from page_ledger.index import PageIndex  # noqa: PLC0415
            _idx = PageIndex(index_path)
            try:
                for page in pages:
                    pid = page.get("page_id")
                    if isinstance(pid, str) and pid:
                        ops_by_page[pid] = _idx.read_ops(pid)
            except PageLedgerError as exc:
                return [], [f"页账原文位读红（fail-closed）：{exc}"]
            finally:
                _idx.close()
        for _ph, group in decisions.items():
            for page in group:
                public = _sp._public(page)
                old_kind = _page_old_kind(page)
                ops = ops_by_page.get(str(page.get("page_id") or ""), {})
                changes = ops.get("changes")
                out.append({"kind": old_kind,
                            "packet_hash": str(public.get("packet_hash") or ""),
                            "source": str(public.get("source") or ""),
                            "changes": changes if isinstance(changes, list) else []})
        return out, []
    events, bad = load_events(DEFAULT_LEDGER)
    if bad:
        return [], [f"签核台账有坏行（fail-closed）：{bad[0]}"]
    retracted, _src, failed = _resolve_retractions(events)
    if failed:
        return [], [f"撤单解析有红（fail-closed）：{next(iter(failed.values()))}"]
    for i, ev in enumerate(events):
        if i in retracted:
            continue
        out.append({"kind": str(ev.get("kind") or ""),
                    "packet_hash": str(ev.get("packet_hash") or ""),
                    "source": str(ev.get("source") or "")})
    return out, []


def signoff_page_read_enabled(environ=None) -> bool:
    """签收流读面切不切页账——判据走**唯一求值点**（R97.2）。

    旧口径（读 SIH_SIGNOFF_PAGE_READ 环境变量）已作废；旧旗仍在环境里 ⇒ 求值点红停。
    缺省（法源段缺席）＝今天的行为：读旧台账（旧面一字不变）。
    """
    from page_ledger.policy import resolve_mode  # noqa: PLC0415 晚加载：避免装载期循环
    return resolve_mode(environ=environ)["read_mode"] == "page_ledger"


def _page_decision_to_old_kind(decision: str) -> str:
    """页 decision 值 → 旧事件种类（读分流回退对表／报错文案用）。"""
    return "human_signed" if decision == "sign" else "signoff_rejected"


def _page_human_decided(ledger_path: Path) -> dict[str, str]:
    """页账生效集里已决的包（human 面）：packet_hash→旧事件种类；页账缺席/空＝{}。

    只对 signoff_human 的生效裁决（未被撤）计——与旧面「HUMAN_KINDS 一包一决」同口；
    页根未设/缺席/空（影子期未迁/未双写）回退空表——调用方以旧台账并集兜底
    （spec §4「页账在场读页，缺席回退」的影子期口径）；页在而坏仍 fail-closed 抛。
    """
    from page_ledger import signoff_pages as _sp  # noqa: PLC0415  旗 on 才装载
    from page_ledger import writer as _writer  # noqa: PLC0415
    from page_ledger.errors import PageLedgerError  # noqa: PLC0415
    from page_ledger.store import PageStore  # noqa: PLC0415
    try:
        root = _writer.shadow_root()
    except PageLedgerError:
        return {}                             # 页根未设＝影子期未开——回退旧行
    pages = [p for p in PageStore(root).iter_pages()
             if p.get("kind") in _sp.PAGE_KINDS]
    decisions, _failed = _sp.effective_decisions(pages)
    out: dict[str, str] = {}
    for packet_hash, group in decisions.items():
        for page in group:
            if page.get("kind") == "signoff_human":
                out.setdefault(packet_hash, _page_decision_to_old_kind(
                    page.get("public", {}).get("decision", "")))
    return out


def _page_dual_write(ev: dict, ledger_path: Path) -> dict:
    """旗 on：台账落行后同事件发一张签收页（红即抛——影子期绝不静默掉页）。

    归因/映射与迁移同表（page_ledger.signoff_pages.event_to_page_draft＋迁移归因规则）；
    撤单行先在页账里按 target 行指纹找被撤页（找不到即拒——撤单必须撤已迁的页）。

    W5 批（批收口）：批键＝**本事件**行指纹（batch:signoff:<ev 指纹>，一次签收事件
    一批＝单页批）——不复用 batch:shadow:<会话/pid>（那个批号无界且永不收口，48 小时
    后会被判 pending 过期红）。发页后按批结算态收口（settled/grown 跳过，不二次收口）。
    同事件重放（同字节行再次落账）按页账 source 对表幂等：页已在账即不再发第二张
    同语义页（否则同批同 sid 两页＝自制红），只确保该批收口。

    锁：**整段（定头→发页→收口）持一次 `_emit_lock`**——emit_signoff_page 与
    close_batch 各自会再取同锁，靠 `_emit_lock` 的同进程同线程重入（深度计数）嵌套
    其中不二次 flock；跨进程由外层 flock 一次性互斥。为什么外层要加：两段各自加锁
    时，两个进程可能都先 emit（同接旧头）再各自收口 ⇒ 账成多头（后续写页直接拒），
    实测复现过（8 进程并发里 2 个报「当前多头」）。本段全程持锁后不再出现交错。
    """
    from page_ledger import signoff_pages as _sp  # noqa: PLC0415  旗 on 才装载
    from page_ledger import writer as _writer  # noqa: PLC0415
    from page_ledger.dag import heads as _dag_heads  # noqa: PLC0415
    from page_ledger.errors import PageLedgerError  # noqa: PLC0415
    from page_ledger.migrate_signoffs import _attribute, emit_signoff_page  # noqa: PLC0415
    from page_ledger.store import PageStore  # noqa: PLC0415

    old_kind = ev.get("kind")
    if old_kind not in _sp.OLD_KIND_MAP:
        raise PageLedgerError(f"签收页双写：事件种类越闭集（不映射）：{old_kind!r}")
    root = _writer.shadow_root()
    policy = _writer._mode_policy_doc()   # R115.3：签收直写径与授权关同源
    attr = _attribute(ev, line_no=0, live=True)   # 实时归因：机器代签 human/retract 拒写
    source = _sp.legacy_line_digest(ev)           # 页 public.source＝旧账行指纹
    batch_id = _writer.batch_key_signoff(source)  # 批键＝事件指纹（有界、即收口键）

    with _writer._emit_lock(root):               # 整段一次锁（内层 emit/close 靠重入）
        store = PageStore(root, policy=policy)
        target_page_id = None
        if old_kind == "signoff_retracted":
            target = ev.get("target")
            tdigest = target.get("digest") if isinstance(target, dict) else None
            if isinstance(tdigest, str):
                for page in store.iter_pages():
                    public = page.get("public")
                    if isinstance(public, dict) and public.get("source") == tdigest:
                        target_page_id = page.get("page_id")
                        break
            if target_page_id is None:
                raise PageLedgerError(
                    f"签收页双写：撤单 target 行指纹 {tdigest!r} 在页账无对应页"
                    f"（撤单必须撤已落页的行——fail-closed）")

        # 同事件重放幂等：页账已有同 source（同字节行）的签收页 ⇒ 不重发第二张页；
        # 该批若已收口则零动作（settled），未收口（上次发页后收口前崩）则补收口。
        existing_page = None
        for page in store.iter_pages():
            if page.get("kind") not in _sp.PAGE_KINDS:
                continue
            public = page.get("public")
            if isinstance(public, dict) and public.get("source") == source:
                existing_page = page
                break
        if existing_page is not None:
            _page_close_signoff_batch(root=root, policy=policy, batch_id=batch_id,
                                      by=attr["by"], replay=None)
            return existing_page

        draft = _sp.event_to_page_draft(
            row=ev, source=source,
            by=attr["by"], via=attr["via"],
            ts=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            batch_id=batch_id,
            on_behalf_of=attr["on_behalf_of"],
            legacy_basis=attr["legacy_basis"],
            target_page_id=target_page_id)
        # 撤单页显式接父：当前 DAG 头 ∪ 被撤页——批清单是批后代的中间格（每批一张清单），
        # 签收页 verifier 只收签收页（清单不在页集里），若撤单页只接清单头，签收子集内
        # 被撤页就不再是祖先（判「撤单只能撤更早页」会假红）。直接以被撤页为父既保住
        # 全账 DAG（头仍是清单，单一头不破），又让签收子集内祖先关系成立。
        parents = None
        if target_page_id is not None:
            parents = tuple(sorted(set(_dag_heads(list(store.iter_pages())))
                                   | {target_page_id}))
        # 原文位（R115.4a）：签收事件原文（去 kind/packet_hash——已在页 kind 与
        # public）整行进本机工作台 ops；只写页形态下旧台账封存，原文以 ops 为准。
        ops = _sp.event_to_ops(ev)
        page = emit_signoff_page(root=root, draft=draft, policy=policy, parents=parents,
                                 ops=ops)
        # replay：非撤单页的草稿可原样重放（同字节幂等）；撤单草稿带 attests，而
        # close_batch 的 replay 键闭集不收 attests（重放会造出缺 attests 的坏撤单页），
        # 故撤单页 replay=None——页已由 emit 落账，收口只建清单。
        replay = None if old_kind == "signoff_retracted" else [draft]
        _page_close_signoff_batch(root=root, policy=policy, batch_id=batch_id,
                                  by=attr["by"], replay=replay)
        return page


def _page_close_signoff_batch(*, root, policy, batch_id: str, by: str, replay) -> dict:
    """签收页单页批收口（批结算态学适配器：empty/settled/grown 跳过，open 才收）。

    调用点须在 `_emit_lock` 内（`_page_dual_write` 全程持锁）——close_batch 自带
    `_emit_lock`，同进程同线程靠重入嵌套、不二次 flock、不致自锁（flock 语义：同线程
    深度计数、跨线程/跨进程由内核互斥；考题面 test_page_ledger_signoff_batch 有实测）。
    """
    from page_ledger import writer as _writer  # noqa: PLC0415
    state = _writer.batch_settlement_state(root=root, batch_id=batch_id, policy=policy)
    if state in ("empty", "settled", "grown"):
        return {"batch_id": batch_id, "state": state, "manifest": None}
    result = _writer.close_batch(root=root, batch_id=batch_id, replay=replay,
                                 by=by, via="signoff.py", policy=policy)
    return {"batch_id": batch_id, "state": state,
            "manifest": result.get("manifest"),
            "pages_in_batch": result.get("pages_in_batch")}


def page_shadow_reconcile(root=None, ledger_path: Path = DEFAULT_LEDGER,
                          policy=None, packet_dirs=(), mandate_ledger=None) -> dict:
    """影子对账（GRA-14 翻面依据）：旧 check 与页 verifier 同跑，出零差证据。

    - 旧面＝check(ledger_path, page_face=False) 全量红单（GRA-14 现行门面）；
    - 页面＝verify_signoff_pages（页模型/撤单生效集/一包一决/来源行/包仓授权状解析）；
    - zero_diff＝两面红单皆空。旗不参与——本函数是显式调用面（不进 check/cmd_check）。
    """
    from page_ledger import signoff_pages as _sp  # noqa: PLC0415  显式调用才装载
    from page_ledger import writer as _writer  # noqa: PLC0415
    from page_ledger.store import PageStore  # noqa: PLC0415
    if root is None:
        root = _writer.shadow_root()
    old_problems, old_stats = check(ledger_path, page_face=False)
    pages = [p for p in PageStore(root).iter_pages()
             if p.get("kind") in _sp.PAGE_KINDS]
    page_problems, page_stats = _sp.verify_signoff_pages(
        pages, policy=policy, ledger_path=ledger_path,
        packet_dirs=packet_dirs, mandate_ledger=mandate_ledger)
    return {
        "old_problems": old_problems,
        "old_stats": old_stats,
        "page_problems": page_problems,
        "page_stats": page_stats,
        "pages": page_stats.get("pages", 0),
        "zero_diff": not old_problems and not page_problems,
    }


def _strip_when(d: dict) -> dict:
    """处置进事件：{fid, action, why}（闭键；why 空串保留——withdraw/escalate 可无理由）。"""
    return {"fid": d["fid"], "action": d["action"], "why": d.get("why", "")}


def _append_event(ledger_path: Path, ev: dict) -> dict:
    """台账唯一写入口（人签/驳/过程事件共用；无时间戳无随机）。

    v2 双写（旗 SIH_SIGNOFF_PAGE_LEDGER on 才走，缺省 off 旧路径一字不变）：落行后
    同事件发一张签收页（page_ledger.signoff_pages 映射；红即抛——影子期绝不静默掉页）。
    只写页形态（R98.5）：不发旧台账——事件只发页，NDJSON 一字不动（页 source＝
    事件规范形指纹，与双写同法；页是唯一账面）。

    配对护栏（2c）：页写开（双写或只写页）且页根已设时，先核「库↔页根同属一对」，
    错配在落行之前就拒。
    """
    # 配对护栏（2c）：页写开且页根已设时，先核「库↔页根同属一对」再落任何一行
    # （2026-12-07T10:22Z 根因：副本库＋生产页根的半对会把页污染进生产页账）。
    from page_ledger import pairing as _pairing  # noqa: PLC0415 旗 off 时零导入成本
    # 写页前置校验（R97.5①）：**在落行之前**核页根在位可写（半截写防护）。
    from page_ledger import writer as _writer  # noqa: PLC0415 晚加载：开关 off 时零导入成本
    _writer.precheck_page_write()
    _pairing.guard_ledger_write(double_write=signoff_page_write_enabled())
    if signoff_page_only_enabled():
        # 只写页账（R98.5）：不开旧台账（NDJSON 链 prev 也不读）——事件整体只发页。
        _page_dual_write(ev, ledger_path)
        return ev
    with open(ledger_path, "a", encoding="utf-8") as f:
        f.write(_canon(ev) + "\n")
    if signoff_page_enabled():
        _page_dual_write(ev, ledger_path)
    return ev


def event_digest(ev: dict) -> str:
    """行指纹＝事件规范形全文哈希（ev: 前缀；撤单引用与对表用，无时间戳无随机）。"""
    return "ev:" + sha16(_canon(ev))


def _resolve_retractions(events: list[dict]) -> tuple[set[int], dict[int, int], dict[int, str]]:
    """单遍解析撤单生效集（check 与 retract 共用）：返回（被撤行号集，
    撤单行号→被撤行号，不生效撤单行号→红单）。

    生效条件（全过才撤得动）：事件体合撤单 schema（键闭集＋target 形如
    {digest: ev:<16hex>, kind}）＋签发人/撤因非空＋target 指到**更早的**实存行
    且行指纹、kind、packet_hash 三处对上＋该行未被更早撤单撤过＋该行不是撤单
    （撤单不可撤——翻案走裁定）。不生效者由 check 报红，不产生撤效果。
    """
    retracted: set[int] = set()
    source: dict[int, int] = {}
    failed: dict[int, str] = {}
    digests = [event_digest(ev) if isinstance(ev, dict) else "" for ev in events]
    for i, ev in enumerate(events):
        if not isinstance(ev, dict) or ev.get("kind") != RETRACT_KIND:
            continue
        target = ev.get("target")
        if set(ev) != RETRACT_EVENT_KEYS:
            failed[i] = (f"#{i} {RETRACT_KIND} 事件体不合 schema（字段闭集 "
                         f"{sorted(RETRACT_EVENT_KEYS)}，实际 {sorted(ev)}）")
            continue
        if not str(ev.get("signer", "")).strip():
            failed[i] = f"#{i} {RETRACT_KIND} 缺签发人"
            continue
        if not str(ev.get("reason", "")).strip():
            failed[i] = f"#{i} {RETRACT_KIND} 缺撤因（撤单必须留一句为什么）"
            continue
        if not (isinstance(target, dict) and set(target) == RETRACT_TARGET_KEYS
                and isinstance(target.get("digest"), str)
                and target["digest"].startswith("ev:") and len(target["digest"]) == 19
                and isinstance(target.get("kind"), str) and target["kind"]):
            failed[i] = (f"#{i} {RETRACT_KIND} target 不合形"
                         f"（须 {{digest: ev:<16hex>, kind: 被撤行事件种类}}）")
            continue
        j = next((k for k in range(i) if digests[k] == target["digest"]), None)
        if j is None:
            failed[i] = (f"#{i} {RETRACT_KIND} 引用不存在的行"
                         f"（行指纹 {target['digest']} 在更早各行对不上）")
            continue
        if events[j].get("kind") == RETRACT_KIND:
            failed[i] = f"#{i} {RETRACT_KIND} 撤单不可撤（target #{j} 也是撤单——翻案走裁定）"
            continue
        if j in retracted:
            failed[i] = f"#{i} {RETRACT_KIND} 重复撤同一行（#{j} 已被更早撤单撤过）"
            continue
        if (events[j].get("kind") != target["kind"]
                or events[j].get("packet_hash") != ev.get("packet_hash")):
            failed[i] = (f"#{i} {RETRACT_KIND} 引用对不上（target 记 {target['kind']}/"
                         f"{ev.get('packet_hash')}，#{j} 实为 {events[j].get('kind')}/"
                         f"{events[j].get('packet_hash')}）")
            continue
        retracted.add(j)
        source[i] = j
    return retracted, source, failed


def retract_event(target_ref: str, by: str, reason: str,
                  ledger_path: Path = DEFAULT_LEDGER,
                  policy: dict | None = None) -> dict:
    """撤一条台账事件（误事件闭集修正·tombstone 形）：追加一行 signoff_retracted——
    引用被撤行的行指纹（ev: 全行哈希）＋该行 kind 与 packet_hash＋撤因＋签发人；
    **不删任何既有行**（append-only 不破），被撤行仍在账可追查。

    审计语义：被撤行不再计入台账红线与热集对表；其「一包一决」资格同步失效
    （被撤的 human_signed 不再算包已决——红线四复红、撤后重签合法）。
    拒撤一律零落账：缺签发人／缺撤因／引用形不合／引用对不上任何行／
    同 packet_hash 多行而引用不唯一（回报候选行指纹，换 ev: 指纹逐行撤）／
    被撤行已被撤过（重复撤）／被撤行是撤单（撤单不可撤，翻案走裁定）。
    """
    try:
        pol = policy if policy is not None else load_policy()
    except PolicyError as e:
        return {"decision": "REFUSED", "reason": f"政策不在场或不合口径：{e}"}
    if not str(by).strip():
        return {"decision": "REFUSED", "reason": "缺签发人（撤单不得无名）"}
    if not str(reason).strip():
        return {"decision": "REFUSED", "reason": "缺撤因（撤单必须留一句为什么，台账不收空头支票）"}
    if signoff_page_only_enabled():
        # 页-only 撤单（R115.2）：写面是页账 ⇒ 目标从页账找（public.source＝行指纹、
        # packet_hash/kind 在页 public；撤单页经双写径落页、attests 指向被撤页）——
        # 沙箱台账与缺省旧台账同法（写面在哪本账，撤单就在哪本账找目标）。
        from page_ledger import read as page_read  # noqa: PLC0415
        from page_ledger import signoff_pages as _sp  # noqa: PLC0415
        pages = _page_signoff_pages(page_read.page_root(), pol)
        retracted_pids, _src, fails = _sp.effective_retractions(pages, policy=pol)
        ref = str(target_ref).strip()
        rows = []
        for page in pages:
            public = page.get("public") or {}
            okind = _page_old_kind(page)
            ph = str(public.get("packet_hash") or "")
            digest = str(public.get("source") or "")
            if okind and ph and digest:
                rows.append({"kind": okind, "packet_hash": ph, "digest": digest,
                             "page_id": page.get("page_id")})
        if ref.startswith("ev:"):
            matches = [row for row in rows if row["digest"] == ref]
        elif ref.startswith("ph:"):
            matches = [row for row in rows if row["packet_hash"] == ref]
        else:
            return {"decision": "REFUSED",
                    "reason": "引用须为行指纹（ev:<16hex>，事件规范形哈希）或 packet_hash（ph:…）"}
        if not matches:
            return {"decision": "REFUSED", "reason": f"引用对不上任何台账行：{ref}"}
        live = [row for row in matches
                if row["page_id"] not in retracted_pids and row["kind"] != RETRACT_KIND]
        if not live:
            return {"decision": "REFUSED",
                    "reason": "该行已被撤过（重复撤）或撤单不可撤（翻案走裁定）"}
        if len(live) > 1:
            return {"decision": "REFUSED",
                    "reason": f"引用不唯一（{len(live)} 行同指纹／同包）——换行指纹（ev:…）逐行撤"}
        row = live[0]
        ev = {"kind": RETRACT_KIND,
              "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
              "packet_hash": row["packet_hash"],
              "target": {"digest": row["digest"], "kind": row["kind"]},
              "signer": str(by).strip(), "reason": str(reason).strip(), "prev": GENESIS}
        _append_event(ledger_path, ev)
        return {"decision": "RETRACTED", "event": ev, "target_kind": row["kind"]}
    if not ledger_path.exists():
        return {"decision": "REFUSED", "reason": f"台账不在场：{ledger_path}"}
    events, _bad = load_events(ledger_path)
    retracted, _src, _fail = _resolve_retractions(events)
    digests = [event_digest(ev) if isinstance(ev, dict) else "" for ev in events]
    ref = str(target_ref).strip()
    if ref.startswith("ev:"):
        matches = [j for j in range(len(events))
                   if isinstance(events[j], dict) and digests[j] == ref]
    elif ref.startswith("ph:"):
        matches = [j for j in range(len(events))
                   if isinstance(events[j], dict)
                   and events[j].get("packet_hash") == ref]
    else:
        return {"decision": "REFUSED",
                "reason": "引用须为行指纹（ev:<16hex>，事件规范形哈希）或 packet_hash（ph:…）"}
    if not matches:
        return {"decision": "REFUSED", "reason": f"引用对不上任何台账行：{ref}"}
    if all(j in retracted for j in matches):
        return {"decision": "REFUSED",
                "reason": "该行已被撤过（重复撤）：" + "、".join(f"#{j}" for j in matches)}
    live = [j for j in matches
            if j not in retracted and events[j].get("kind") != RETRACT_KIND]
    if not live:
        return {"decision": "REFUSED",
                "reason": "撤单不可撤（target 是撤单——翻案走裁定）："
                          + "、".join(f"#{j}" for j in matches)}
    if len(live) > 1:
        return {"decision": "REFUSED",
                "reason": f"引用不唯一（{len(live)} 行同指纹／同包）——换行指纹（ev:…）逐行撤",
                "candidates": [{"line": j, "digest": digests[j],
                                "kind": events[j].get("kind")} for j in live]}
    j = live[0]
    if not isinstance(events[j].get("packet_hash"), str) or not events[j].get("kind"):
        return {"decision": "REFUSED",
                "reason": f"#{j} 形不合（缺 packet_hash 或 kind）无从引用——翻案走裁定"}
    prev = events[-1]["packet_hash"] if events else GENESIS
    ev = {"kind": RETRACT_KIND,
          "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
          "packet_hash": events[j]["packet_hash"],
          "target": {"digest": digests[j], "kind": events[j]["kind"]},
          "signer": str(by).strip(), "reason": str(reason).strip(), "prev": prev}
    _append_event(ledger_path, ev)
    return {"decision": "RETRACTED", "event": ev, "line": j,
            "target_kind": events[j]["kind"]}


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


def write_packet_file(packet: dict, name: str, policy: dict | None = None,
                      store: Path | None = None) -> Path:
    """把签核包写进包仓（intake --write 落盘成功后自动调；JSON 排键确定，字节可重放）。

    store 缺省＝政策件 [packet].store；夹具可注入临时包仓（不碰生产包仓）。
    """
    store = store if store is not None else packet_store(policy)
    store.mkdir(parents=True, exist_ok=True)
    path = store / f"{name}.json"
    path.write_text(json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2)
                    + "\n", encoding="utf-8")
    return path


def check_packet_file(doc: dict, tag: str, policy: dict | None = None) -> list[str]:
    """红线三·包文件自洽四查：字段闭集／摘要逐项重算／packet_hash／content_hash。

    纯求值：只吃包内容，只吐红单。篡改包内任一字段，四查必红其一。
    字段闭集与摘要键按**包内政策版本**选表（RUL probe-layers §五）：现版包按现版
    六件套闭集；修订链上老版本包按其签发时冻结闭集——历史包零追改，照样四查。
    """
    pol = policy if policy is not None else load_policy()
    if doc.get("kind") in MANDATE_PACKET_KINDS or str(doc.get("packet_hash", "")).startswith("mp:"):
        return check_mandate_packet(doc, tag, pol)
    pref = doc.get("policy")
    schema = (schema_for(pol, pref.get("version"))
              if isinstance(pref, dict) and isinstance(pref.get("version"), str) else None)
    if schema is None:
        return [f"包 {tag} 政策版本 {pref.get('version') if isinstance(pref, dict) else None!r}"
                f" 既非现版也不在修订链（sp:{pol['_version'][3:11]}…）"]
    got = set(doc)
    if got != schema["fields"]:
        return [f"包 {tag} 字段不符闭集（{pref.get('version')[:11]}… 口径）："
                f"多 {sorted(got - schema['fields'])} 少 {sorted(schema['fields'] - got)}"]
    problems: list[str] = []
    basis, b = doc["basis"], {}
    id_table = doc["identity_table"]
    want = {
        "identities_digest": "idx:" + sha16(_canon(id_table)),
        "closure_digest": "cl:" + sha16(_canon(doc["blast_closure"])),
        "dedup_digest": "dd:" + sha16(_canon(doc["dedup_scan"])),
        "lint_digest": "gl:" + sha16(_canon(doc["gloss_lint"])),
        "rt_digest": "rt:" + sha16(_canon(doc["rt_four_check"])),
        "neighbors_digest": "nb:" + sha16(_canon(doc.get("neighbors"))),
    }
    for k in schema["digest_keys"]:
        if basis.get(k) != want[k]:
            problems.append(f"包 {tag} 摘要 {k} 与重算不符（对应件被改或哈希伪造）")
    stable = sum(1 for row in id_table if row[1] == row[2])
    if basis.get("identities_stable") != stable:
        problems.append(f"包 {tag} identities_stable 与身份对比表不符"
                        f"（记 {basis.get('identities_stable')}，表 {stable}）")
    # R130.3(8)：changes 与 change_detail **逐项对齐**——条数／fact_id／kinds 逐项
    # 一致；带摘要的项，摘要须与 change_detail 里的 detail 现算相符（政策项的
    # before/after 亦与 detail 里的前后内容相符）。「先造后换」（造包后整体换掉
    # changes 再重算两个哈希）在这里必红：换上的清单与包内其余各节（波及闭包／
    # 查重／lint／RT／近邻——都按原清单算）对不上的形状被逐项对表抓出来。
    # 范围裁定：只对 change_detail **非空** 的包做逐项对表——生产造包面
    # （build_packet／build_window_packet 同一条装配路径）恒带逐项 change_detail；
    # change_detail 缺席／空表＝手造事件夹具（不产出包文件），不在本查范围。
    cd = doc.get("change_detail")
    if isinstance(cd, list) and cd:
        if len(cd) != len(doc["changes"]):
            problems.append(f"包 {tag} changes 与 change_detail 条数不齐"
                            f"（{len(doc['changes'])}／{len(cd)}）"
                            "——疑似换过变更清单")
        else:
            for idx, (ch, det) in enumerate(zip(doc["changes"], cd)):
                if (ch.get("fact_id") != det.get("fact_id")
                        or ch.get("kinds") != det.get("kinds")):
                    problems.append(f"包 {tag} 第 {idx} 项 changes 与 change_detail "
                                    "不对齐（fact_id／kinds）——疑似换过变更清单")
                    continue
                detail = det.get("detail")
                if (("before_sha" in ch or "after_sha" in ch)
                        and isinstance(detail, dict)):
                    pd = detail.get("policy_changed")
                    if (not isinstance(pd, dict)
                            or pd.get("before") != ch.get("before_sha")
                            or pd.get("after") != ch.get("after_sha")):
                        problems.append(f"包 {tag} 第 {idx} 项 before/after 与 "
                                        "change_detail 内容不符——疑似换过变更清单")
                dig = ch.get("detail_digest")
                if dig is not None and isinstance(detail, dict):
                    if dig != "dg:" + sha16(_canon(detail)):
                        problems.append(f"包 {tag} 第 {idx} 项 detail 摘要与 change_detail "
                                        "现算不符——疑似换过变更清单")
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
        problems += check_packet_file(doc, path.stem, pol)
    return problems, n


# ==========================================================================
# 五、红线六·审计回放（RUL probe-layers §四）：已签事件的近邻处置与当前重算对表
# ==========================================================================
def _identity_transitions(doc: dict):
    """逐条产出 (fact_id, prev_identity, new_identity)——包内「签发时点」身份记录。

    D1 六件套包＝identity_table 的 [fid, before, after] 行（存活条目的全量快照）；
    证据包＝evidence.items.identity_wave.rows 的 {fact, old, new}（E1/E2 不产六件套）。
    """
    it = doc.get("identity_table")
    if isinstance(it, list):
        for row in it:
            if (isinstance(row, list) and len(row) == 3
                    and all(isinstance(x, str) for x in row)):
                yield row[0], row[1], row[2]
    rows = (((doc.get("evidence") or {}).get("items") or {})
            .get("identity_wave") or {}).get("rows")
    if isinstance(rows, list):
        for r in rows:
            if (isinstance(r, dict) and isinstance(r.get("fact"), str)
                    and isinstance(r.get("old"), str) and isinstance(r.get("new"), str)):
                yield r["fact"], r["old"], r["new"]


def _signed_identity_of(doc: dict, fid: str) -> str | None:
    """包内动血条目在**签发时点**的身份：change_detail 的 after 值。

    D1 身份表只收「存活条目」（before∩after），本包新加／改写的条目本身不在表里；
    它的签发时点身份只能从变更明细取：新增＝added 的后段，改写＝identity 的后段。
    """
    for row in doc.get("change_detail") or []:
        if not (isinstance(row, dict) and row.get("fact_id") == fid):
            continue
        detail = row.get("detail")
        if not isinstance(detail, dict):
            continue
        for key in ("identity", "added"):
            val = detail.get(key)
            if (isinstance(val, list) and len(val) == 2
                    and isinstance(val[1], str) and val[1]):
                return val[1]
    return None


def _packet_identity_map(doc: dict) -> dict[str, str]:
    """包内每条公式在**签发时点**的身份（identity_table 的 after／identity_wave 的 new）。

    动血条目自身也要收：D1 身份表只收存活条目，本包公式的自己不在表里；不补则
    「本包公式自身改写 → 它与邻居的 sim 漂移」永远没有候选，只能红成「语料文本
    已被改」，归因链明明存在却用不上（I2b 实锤）。"""
    out = {fid: new for fid, _old, new in _identity_transitions(doc)}
    for fid in _blood_fids(doc):
        if fid not in out:
            ident = _signed_identity_of(doc, fid)
            if ident:
                out[fid] = ident
    return out


def drift_edges_from(signed_docs, include_docs=()) -> dict[tuple[str, str], list[dict]]:
    """从已签包的身份记录建有向边 prev→new（多跳归因图）。

    signed_docs／include_docs 元素均为 (tag, doc)。include_docs 只收「本批自身的包」
    （RUL drift-attribution §六：正在签的那张包可作来源，否则死锁）；未签且非本批的
    包不进图（§五：未签改动不构成归因）。
    """
    edges: dict[tuple[str, str], list[dict]] = {}
    for tag, doc in list(signed_docs) + list(include_docs):
        ph = doc.get("packet_hash")
        for fid, old, new in _identity_transitions(doc):
            if old == new or old == GENESIS or new == GENESIS:
                continue
            edges.setdefault((old, new), []).append(
                {"tag": tag, "packet_hash": ph, "fact_id": fid,
                 "from": old, "to": new})
    return edges


def signed_drift_docs(events: list[dict], packets: dict,
                      retracted: set[int] | frozenset[int] = frozenset()
                      ) -> list[tuple[str, dict]]:
    """台账里**已签**事件引用的包（human_signed／evidence_signed／delegated_signed）
    ——归因唯一来源。

    代签（delegated_signed）是「有授权状的机器签」，与证据签同级；被拒签（撤销／越界／
    过期）不落账，故不在 events 里、自然不入图。撤单行不计；未签的包不在台账事件里，
    自然不入图（RUL drift-attribution §五）。
    """
    out: list[tuple[str, dict]] = []
    for j, ev in enumerate(events):
        if j in retracted or ev.get("kind") not in DRIFT_SIGNED_KINDS:
            continue
        found = packets.get(ev.get("packet_hash"))
        if found is not None:
            out.append(found)
    return out


def find_drift_chain(edges: dict, start: str, goal: str) -> list[dict] | None:
    """在身份变迁图里找 start→goal 的有向路（BFS 最短路；同变迁多来源取确定序）。"""
    if not start or not goal:
        return None
    if start == goal:
        return []
    frontier: list[tuple[str, list[dict]]] = [(start, [])]
    seen = {start}
    while frontier:
        node, path = frontier.pop(0)
        for (a, b), recs in sorted(edges.items()):
            if a != node or b in seen:
                continue
            rec = sorted(recs, key=lambda r: (str(r.get("tag") or ""),
                                              str(r.get("packet_hash") or "")))[0]
            step = {"tag": rec.get("tag"), "packet_hash": rec.get("packet_hash"),
                    "fact_id": rec.get("fact_id"), "from": a, "to": b}
            if b == goal:
                return path + [step]
            seen.add(b)
            frontier.append((b, path + [step]))
    return None


def _drift_candidates(facts, snap: dict, identity_map: dict,
                      edges: dict) -> list[dict]:
    """候选漂移：包内记的签发时点身份 ≠ 现语料身份；附归因链（None＝缺链）。"""
    cur_facts = snap.get("facts", {})
    out: list[dict] = []
    for fid in facts:
        old = identity_map.get(fid)
        now = (cur_facts.get(fid) or {}).get("identity")
        if not (isinstance(old, str) and isinstance(now, str)) or old == now:
            continue
        out.append({"fact_id": fid, "from": old, "to": now,
                    "chain": find_drift_chain(edges, old, now)})
    return out


def _drift_reason(rec: dict, audited: str) -> str:
    chain = " → ".join(
        f"{s.get('tag')}（{s.get('fact_id')} {s.get('from')} → {s.get('to')}）"
        for s in rec.get("chain") or [])
    return (f"身份漂移归因：{rec['fact_id']} 由 {rec['from']} 漂到 {rec['to']}；"
            f"已签包链 {chain}；被解释的包 {audited}")


def record_drift_events(ledger_path: Path, attributions: list[dict], policy: dict,
                        events: list[dict] | None = None) -> int:
    """把归因结果落成 drift_attributed 过程事件（append-only，幂等）。

    同一 (fact_id, from, to) 已有归因行即跳过——check 反复跑不会追加重复行。
    """
    if not attributions:
        return 0
    evs = events if events is not None else load_events(ledger_path)[0]
    have = {(d.get("fact_id"), d.get("from"), d.get("to"))
            for e in evs if e.get("kind") == DRIFT_KIND
            for d in [e.get("drift") if isinstance(e.get("drift"), dict) else {}]}
    last = evs[-1].get("packet_hash") if evs else GENESIS
    n = 0
    for a in attributions:
        key = (a["fact_id"], a["from"], a["to"])
        if key in have or not a.get("chain"):
            continue
        ev = {"kind": DRIFT_KIND,
              "policy": {"id": policy["policy"]["id"], "version": policy["_version"]},
              "packet_hash": a.get("audited_packet") or "",
              "signer": "signoff-check",
              "reason": _drift_reason(
                  a, a.get("audited_event") or a.get("audited_packet") or "?"),
              "drift": {"fact_id": a["fact_id"], "from": a["from"], "to": a["to"],
                        "chain": a["chain"]},
              "prev": last}
        _append_event(ledger_path, ev)
        last = ev["packet_hash"]
        have.add(key)
        n += 1
    return n


def audit_neighbors(ev: dict, doc: dict, pol: dict,
                    face: dict | None = None, snap: dict | None = None,
                    identity_map: dict | None = None,
                    drift_edges: dict | None = None,
                    attributions: list | None = None,
                    audited_tag: str = "",
                    symbol_names: set[str] | None = None,
                    term_data=None,
                    eye_policy: dict | None = None) -> list[str]:
    """对一个带近邻处置的 human_signed 事件做审计回放，返回红单（空＝过）。

    对表面（全按**当前**语料世界现算）：
      一、包内相似度器铭牌 vs 现装铭牌——换装（v2 分意器）未复审即红；
      二、现算热集（每条近邻前 hot_topk 名，第一名须过保底线）逐条须有处置——
          「仍在前 k 名而无处置」即红；
      三、处置理由为空/纯空话（地板检查）或 action 非 distinct（人签事件只收 distinct）即红；
      四、distinct 而今 L1/L2 现判重（后来真重了）即红。
    夹具可注入 face／snap（世界快照）；缺省＝盘上现况。symbol_names／term_data／
    eye_policy 可传入本次 check 已装载的纯读输入；session 不由此复用，双跑仍各新开。

    眼睛面（RUL eye-socket §四·红线六适配）：
      零、现版包缺眼睛清单（eyes）即红；清单缺在役眼（被抹掉的静默缺席）即红；
      一、deterministic 眼现场重算对表——定排者榜 sim 逐条对＋确定提名者提名恰等对表；
      二、anchored 眼读录音对表——响应哈希入包而录音不在场／指纹不自洽／提名与录音
          不符即红；包说在场而提名无哈希、包说缺席而有提名即红；
      三、现算热集（定排者前 k ∪ 追加提名）逐条须有处置——「仍在热集而无处置」即红；
      四、处置理由为空/纯空话（地板检查）或 action 非 distinct 即红；
      五、distinct 而今 L1/L2 现判重（后来真重了）即红。

    身份漂移归因（RUL drift-attribution）：sim／确定提名与包内冻结值不符时**不直接
    判红**——先看是包内哪条公式的身份从签发时点漂到了现语料，再在已签包的身份变迁
    链里找路（drift_edges，多跳）。找得到＝归因成功：不红，归因记录进 attributions
    （check 落 drift_attributed 过程事件）；找不到＝红，点名公式、从哪个值漂到哪个值、
    缺哪一段链。identity_map 缺省＝包内 identity_table／identity_wave 的签发时点值。
    """
    sys.path.insert(0, str(PY))
    import eyes as eyes_mod
    import probe

    problems: list[str] = []
    tag = ev.get("packet_hash", "?")[:14]
    nb = doc.get("neighbors") or {}
    if identity_map is None:
        identity_map = _packet_identity_map(doc)
    if drift_edges is None:
        drift_edges = {}
    if attributions is None:
        attributions = []
    audited = audited_tag or str(doc.get("packet_hash") or "?")
    if nb.get("sim") != probe.SIM_NAMEPLATE:
        problems.append(f"事件 {tag} 包内相似度器铭牌 {nb.get('sim')!r} ≠ 现装 "
                        f"{probe.SIM_NAMEPLATE}——换装后老处置未复审（RUL probe-layers §四）")
        return problems
    eye_shaped = isinstance(nb.get("eyes"), list) and bool(nb.get("eyes"))
    if not eye_shaped:
        problems.append(f"事件 {tag} 包内近邻节缺眼睛清单（eyes）——现版包必带眼睛清单"
                        f"（eye id＋铭牌哈希＋缺席如实记，RUL eye-socket）")
        return problems
    # —— 眼睛清单查：清单必须罩住**签发时**在役名单（老包按签发口径验——名册扩员
    # 不追改老事件；老政策全文不入档，以包内 eye_policy 指纹辨新老：现版事件按
    # 现名册全查，老版事件只查清单内眼在册且形合，不追新眼在不在清单）——
    try:
        epol = eye_policy if eye_policy is not None else eyes_mod.load_policy()
        roster_ids = {epol["policy"]["ranker"], *epol["policy"]["nominators"]}
    except eyes_mod.EyeError as e:
        return problems + [f"事件 {tag} 眼睛政策不可载：{e}"]
    listed_ids = {e.get("id") for e in nb["eyes"] if isinstance(e, dict)}
    signed_current = str(nb.get("eye_policy") or "") == str(epol.get("_version") or "")
    if signed_current:
        gone = sorted(roster_ids - listed_ids)
        if gone:
            problems.append(f"事件 {tag} 眼睛清单缺在役眼：{'、'.join(gone)}"
                            f"（缺席必须如实记「absent」，不许静默抹掉——配置说在役）")
    else:
        unknown = sorted(listed_ids - set(eyes_mod.REGISTRY))
        if unknown:
            problems.append(f"事件 {tag} 眼睛清单含不在册眼：{'、'.join(unknown)}"
                            f"（签发时口径下也不在册——清单可疑）")
    listed_by_id = {e.get("id"): e for e in nb["eyes"] if isinstance(e, dict)}
    det_ids = {eid for eid in listed_ids
               if eid in eyes_mod.REGISTRY
               and eyes_mod.REGISTRY[eid].determinism == "deterministic"}
    anc_ids = {eid for eid in listed_ids
               if eid in eyes_mod.REGISTRY
               and eyes_mod.REGISTRY[eid].determinism == "anchored"}

    if snap is None:
        snap = repo_snapshot()
    if face is None:
        if term_data is None:
            term_data = probe.load_terms()
        face = _neighbors_face_from(snap, exclude=frozenset(_blood_fids(doc)),
                                    term_data=term_data)
    if symbol_names is None:
        symbol_names = probe.load_symbol_names()
    for fid in _blood_fids(doc):
        if fid not in snap.get("facts", {}):
            problems.append(f"事件 {tag} 包内动血条目 {fid} 已不在册——审计无从重算"
                            f"（fail-closed：删公式走 D5 裁定并先了结本签）")
            return problems
    recomputed = _recompute_neighbors(doc, pol, face=face, snap=snap,
                                      session=_deterministic_eyes(eyes_mod, policy=epol),
                                      symbol_names=symbol_names, term_data=term_data)
    # —— deterministic 眼现场重算对表（锚定眼按录音对表，不参与现场重算）——
    recompute_twice = _recompute_neighbors(doc, pol, face=face, snap=snap,
                                           session=_deterministic_eyes(eyes_mod, policy=epol),
                                           symbol_names=symbol_names, term_data=term_data)
    if eyes_mod.canon(recomputed) != eyes_mod.canon(recompute_twice):
        problems.append(f"事件 {tag} 确定眼双跑 diff 非零（定排者/剧本眼非确定——底线被破）")
    for row in nb.get("by_fact", []):
        fid = row.get("fact_id")
        rr = recomputed.get(fid, {})
        stored_sims = {e["fid"]: e.get("sim") for e in row.get("entries", [])
                       if isinstance(e, dict) and e.get("fid")}
        fresh_sims = {e["fid"]: e.get("sim") for e in rr.get("entries", [])
                      if isinstance(e, dict) and e.get("fid")}
        for o in sorted(set(stored_sims) & set(fresh_sims)):
            if stored_sims[o] != fresh_sims[o]:
                cands = _drift_candidates([fid, o], snap, identity_map, drift_edges)
                explained = [c for c in cands if c["chain"] is not None]
                if explained:
                    for c in explained:
                        attributions.append({**c, "audited_packet": doc.get("packet_hash"),
                                             "audited_event": ev.get("packet_hash")})
                    continue
                miss = [c for c in cands if c["chain"] is None]
                if miss:
                    c = miss[0]
                    problems.append(
                        f"事件 {tag} 定排者重算漂移：{o} 包内 sim "
                        f"{stored_sims[o]:.4f} ≠ 现算 {fresh_sims[o]:.4f}；归因失败："
                        f"公式 {c['fact_id']} 身份 {c['from']} → {c['to']} 缺链"
                        f"（无已签包解释这一段变迁）")
                else:
                    problems.append(f"事件 {tag} 定排者重算漂移：{o} 包内 sim "
                                    f"{stored_sims[o]:.4f} ≠ 现算 {fresh_sims[o]:.4f}"
                                    f"（语料文本已被改——deterministic 眼现场重算对表）")
        stored_det = sorted((n.get("fid"), n.get("by"), n.get("why"))
                            for n in row.get("nominations", [])
                            if isinstance(n, dict) and n.get("by") in det_ids)
        fresh_det = sorted((n.get("fid"), n.get("by"), n.get("why"))
                           for n in rr.get("nominations", [])
                           if isinstance(n, dict) and n.get("by") in det_ids)
        if stored_det != fresh_det:
            diff = {x[0] for x in set(stored_det) ^ set(fresh_det)} | {fid}
            cands = _drift_candidates(sorted(diff), snap, identity_map, drift_edges)
            explained = [c for c in cands if c["chain"] is not None]
            if explained:
                for c in explained:
                    attributions.append({**c, "audited_packet": doc.get("packet_hash"),
                                         "audited_event": ev.get("packet_hash")})
            else:
                miss = [c for c in cands if c["chain"] is None]
                if miss:
                    c = miss[0]
                    problems.append(
                        f"事件 {tag} 确定提名者漂移：包内 {stored_det[:2]} ≠ 现算 "
                        f"{fresh_det[:2]}；归因失败：公式 {c['fact_id']} 身份 "
                        f"{c['from']} → {c['to']} 缺链（无已签包解释这一段变迁）")
                else:
                    problems.append(f"事件 {tag} 确定提名者漂移：包内 {stored_det[:2]} ≠ 现算 "
                                    f"{fresh_det[:2]}（规则件或语料已变——现场重算对表）")
    # —— anchored 眼读录音对表 ——
    for row in nb.get("by_fact", []):
        fid = row.get("fact_id")
        for n in row.get("nominations", []):
            if not (isinstance(n, dict) and n.get("by") in anc_ids):
                continue
            eye_row = listed_by_id.get(n.get("by"), {})
            rh = n.get("response_hash")
            if not rh:
                problems.append(f"事件 {tag} anchored 眼 {n.get('by')} 的提名 {n.get('fid')}"
                                f"缺响应哈希（原始响应哈希必须入包——审计回放用）")
                continue
            problems += [f"事件 {tag} {m}" for m in eyes_mod.verify_recording(rh)]
            rec = eyes_mod.read_recording(rh)
            if rec is not None:
                from eyes.llm import LlmJudge  # noqa: PLC0415  录音回放解析与真眼同源
                got = sorted((x["fid"], x["why"]) for x in LlmJudge._parse(rec.get("raw", "")))
                want = sorted((m.get("fid"), m.get("why"))
                              for m in row.get("nominations", [])
                              if isinstance(m, dict) and m.get("by") == n.get("by")
                              and m.get("response_hash") == rh)
                if got != want:
                    problems.append(f"事件 {tag} 录音 {rh[:11]}… 回放提名 {got} ≠ 包内 "
                                    f"{want}（提名与录音不符——anchored 眼读录音对表）")
            if eye_row.get("status") != "present":
                problems.append(f"事件 {tag} 眼睛清单记 {n.get('by')}="
                                f"{eye_row.get('status')} 而包内却有它的提名（缺席不得提名）")
    # 注：anchored 眼记在场而全包无其提名＝合法（模型可答「无同构」，空提名也是提名）；
    # 缺席而有提名＝红（上面已抓）。

    # —— 热集处置面（型一/二/三）——
    recomputed_hot: dict[str, dict] = {}
    for _fid, rr in recomputed.items():
        for h in rr.get("hot", []):
            if isinstance(h, dict) and h.get("fid"):
                recomputed_hot[h["fid"]] = h
    given = {d.get("fid"): d for d in (ev.get("neighbors") or [])
             if isinstance(d, dict) and d.get("fid")}
    # 处置覆盖按**包内冻结热集**核（老包按签发时口径验——语料增长后，后来入册的
    # 新式挤进老包的现算热集不追签，如实记注；真判重另由 _dup_now 全册现算抓，
    # 两不耽误——v2 语法批立法注记，intent-dock-1 丙项施工期发现）。
    recorded_hot: set = set()
    for rr in doc.get("neighbors", {}).get("by_fact", []) or []:
        if isinstance(rr, dict):
            recorded_hot |= {h.get("fid") for h in (rr.get("hot") or [])
                             if isinstance(h, dict) and h.get("fid")}
    dupmap = _dup_now(doc, snap, face)
    ranked = sorted(recomputed_hot, key=lambda f: -float(recomputed_hot[f].get("sim", 0.0)))
    latecomers: list[str] = []
    for rank, fid in enumerate(ranked, start=1):
        d = given.get(fid)
        if d is None:
            if fid in recorded_hot:
                problems.append(f"事件 {tag} 近邻 {fid} 现算居热集"
                                f"（第 {rank} 名，sim {float(recomputed_hot[fid].get('sim', 0.0)):.4f}）"
                                f"而无处置——热集无处置")
            else:
                latecomers.append(f"{fid}(#{rank})")
            continue
        if d.get("action") != "distinct":
            problems.append(f"事件 {tag} 近邻 {fid} 处置 {d.get('action')!r} 不是 "
                            f"distinct（人签事件只收 distinct；withdraw/escalate 走过程事件）")
        elif not _why_floor(d.get("why", ""), pol, symbol_names=symbol_names,
                            term_names=term_data[1] if term_data is not None else None):
            problems.append(f"事件 {tag} 近邻 {fid} 处置理由为空/纯空话——"
                            f"须含符号表内符号名、词册词条或政策结构词之一")
    for fid in sorted(dupmap):
        if any(isinstance(d, dict) and d.get("action") == "distinct"
               for d in (ev.get("neighbors") or [])):
            problems.append(f"事件 {tag} 近邻处置 distinct 而包内 {fid} 今 L1/L2 现判重"
                            f"（撞 {'、'.join(dupmap[fid])}）——后来真重了，处置失据")
    return problems


# ==========================================================================
# 五之二、check：扫台账执行六红线（判据从政策件读入，代码只求值）
# ==========================================================================
def audit_voluntary(ev: dict, doc: dict, pol: dict,
                    symbol_names: set[str] | None = None,
                    term_data=None) -> list[str]:
    """自愿处置事件回放（RUL probe-trigger-relative）：只收清单内条目、只收 distinct、理由过地板。"""
    problems: list[str] = []
    tag = ev.get("packet_hash", "?")[:14]
    listed = _listed_entries(doc.get("neighbors") or {})
    for d in ev.get("neighbors") or []:
        fid = d.get("fid") if isinstance(d, dict) else None
        if not fid:
            problems.append(f"自愿处置事件 {tag} 处置体缺 fid")
            continue
        if fid not in listed:
            problems.append(f"自愿处置事件 {tag} 条目 {fid} 不在机器近邻清单"
                            f"（自愿只许引用清单，不能自编对象）")
        if d.get("action") != "distinct":
            problems.append(f"自愿处置事件 {tag} 条目 {fid} action "
                            f"{d.get('action')!r} 非 distinct（自愿只收 distinct）")
        elif not _why_floor(d.get("why", ""), pol, symbol_names=symbol_names,
                            term_names=term_data[1] if term_data is not None else None):
            problems.append(f"自愿处置事件 {tag} 条目 {fid} 理由为空/纯空话")
    return problems


def _check_from_pages(*, policy: dict, packet_dir: Path | None,
                      evidence_packet_dir: Path | None, assets_path: Path | None,
                      asset_root: Path | None, is_committed=None) -> tuple[list[str], dict]:
    """页账体检（R115.2）：签收页全量 verifier ＋ 包仓体检 ＋ 授权状页态 ＋ 资产页账签线。

    - 红单＝verify_signoff_pages（页模型/撤单生效集/一包一决/来源行/包仓指空）
      ＋**包仓逐包四查（R145-A①：与旧路形态同等，不许切后归零）**＋证据包照查
      ＋授权状包四查＋授权状页态红（_page_mandate_rows）
      ＋红线四页账等价（packet 档包无签/驳决定且已成仓库 ⇒ 红）
      ＋资产漂移（check_assets 页账签线）；
    - 不读旧签收台账与授权状旧账；旧台账六红线（prev 链/行数/归因）审计的是
      已封存旧账——切前体检已核，切后体检对象＝页账本（detail.page_mode=True）；
    - 授权状 delegated 页的 mandate_ledger 核（六之授权状 granted 行）由页态
      _page_mandate_rows 承接（mandate_ledger 旧账不传）。
    """
    # 页模型校验要的是**账本政策件**（core/law/ledger-policy.toml 的 [page] 段），
    # 不是签收政策件——签收政策的 load_policy 载的是 signoff-policy.toml。
    # （复核必改：切后 check 恒红「政策件缺 [page] 段」的根因。）
    from page_ledger.policy import load_policy as _page_policy_load  # noqa: PLC0415
    ledger_policy = _page_policy_load()
    root = page_read_page_root(ledger_policy)
    pages = _page_signoff_pages(root, ledger_policy)
    from page_ledger import signoff_pages as _sp  # noqa: PLC0415
    store = packet_dir if packet_dir is not None else packet_store(policy)
    ev_store = evidence_packet_dir if evidence_packet_dir is not None \
        else DEFAULT_EVIDENCE_PACKET_STORE
    # 指空解析的包仓池＝三仓（旧路 :4612-4614 同池：签收包＋证据包＋授权状包；
    # 委托页的 packet_hash 可指证据包——R145-A① 首轮实抓：只给签收仓时 5 张
    # 委托页假红「指空」）。
    reds, stats = _sp.verify_signoff_pages(
        pages, policy=ledger_policy,
        packet_dirs=[str(store), str(ev_store), str(DEFAULT_MANDATE_PACKET_STORE)])
    # —— R145-A①：包仓体检与旧路形态同等（红线三包面：逐包四查）——
    packet_problems, n_packets = check_packets(store, policy)
    reds += packet_problems
    # —— 证据包照查（旧路 :4335-4338 同款）——
    for _ph, (_tag, edoc) in scan_packets(ev_store).items():
        reds += [f"证据包 {_tag}：{p}" for p in check_evidence_packet_file(edoc, _tag, policy)]
    # —— 授权状包四查（旧路 :4332-4334 同款）——
    for _ph, (_tag, mdoc) in _scan_mandate_packets().items():
        reds += [f"授权状包 {_tag}：{p}" for p in check_mandate_packet(mdoc, _tag, policy)]
    # —— 红线四页账等价：packet 档包在页账无签/驳决定且已成仓库 ⇒ 红（旧路
    #    :4619-4628 同判；决定面＝页账生效集的人签/驳＋escalated 过程页豁免）——
    decisions, _dec_fail = _sp.effective_decisions(pages, ledger_policy)
    decided = set(decisions)
    for page in pages:
        if page.get("kind") == "signoff_process" \
                and (page.get("public") or {}).get("process") == "escalated":
            ph = (page.get("public") or {}).get("packet_hash")
            if isinstance(ph, str):
                decided.add(ph)
    committed = is_committed if is_committed is not None else _git_committed
    ptiers = packet_tiers(policy)
    unsigned_old = []
    for ph, (tag, doc) in sorted(scan_packets(store).items(), key=lambda kv: kv[1][0]):
        if doc.get("tier") in ptiers and ph not in decided:
            rel = (store / f"{tag}.json").relative_to(ROOT).as_posix() \
                if (store / f"{tag}.json").is_relative_to(ROOT) else f"{tag}.json"
            if committed(rel):
                unsigned_old.append(tag)
    if unsigned_old:
        reds.append(f"packet 档（{sorted(ptiers)}）包无签/驳页且非本批新建："
                    f"{'、'.join(unsigned_old)}（人点头入账：页账形态按页账正常签）")
    store_dir = packet_dir if packet_dir is not None else DEFAULT_MANDATE_PACKET_STORE
    mandate_rows, mandate_problems = _page_mandate_rows(
        root, ledger_policy, mandate_packet_dirs=(str(store_dir),))
    reds += [f"授权状页态：{p}" for p in mandate_problems]
    # 资产漂移归因（R115.2 豁免）：check_assets 走旧面（ledger_path=缺省旧台账），
    # 归因逻辑只一份——页账分支不另制资产判定（必改：切后 check 恒 3 条 drift 的根因）。
    # 旧账在此语境是「对账只读源」（R98.7 切换手册 §3），非活账读面。
    asset_problems, asset_rows = check_assets(
        declaration_path=assets_path, ledger_path=DEFAULT_LEDGER,
        packet_dir=packet_dir, policy=policy, root=asset_root,
        page_face=False)
    reds += asset_problems
    detail = {"page_mode": True, "pages": len(pages),
              "signoff_pages": stats.get("pages", 0),
              "decisions_effective": stats.get("decisions_effective", 0),
              "retracts": stats.get("retracts", 0),
              "mandates": len(mandate_rows),
              "mandate_active": sum(1 for row in mandate_rows
                                    if row.get("event") == "granted"),
              "assets": {"total": len(asset_rows),
                         "signed": sum(1 for row in asset_rows
                                       if row["status"] == "signed"),
                         "drift": sum(1 for row in asset_rows
                                      if row["status"] == "drift"),
                         "missing": sum(1 for row in asset_rows
                                        if row["status"] == "missing"),
                         "unsigned": sum(1 for row in asset_rows
                                         if row["status"] == "unsigned"),
                         "rows": asset_rows, "problems": asset_problems},
              "events": 0, "packets": n_packets}
    return reds, detail


def check(ledger_path: Path = DEFAULT_LEDGER,
          policy: dict | None = None,
          packet_dir: Path | None = None,
          is_committed=None,
          audit_face: dict | None = None,
          audit_snap: dict | None = None,
          assets_path: Path | None = None,
          asset_root: Path | None = None,
          mandate_ledger: Path | None = None,
          evidence_packet_dir: Path | None = None,
          record_attribution: bool | None = None,
          drift_include: list | None = None,
          page_face: bool | None = None) -> tuple[list[str], dict]:
    """返回（问题列表，统计）。空列表＝六红线零红。

    红线一：无政策引用或政策版本既非现版也不在 [[superseded]] 修订链；
    红线二：非 auto 档出现 auto_signed 或变更种类越档；
    红线三：packet_hash 重复（裁决事件面）／（auto_signed）与重算不符／prev 链断；
            包仓逐包四查（按包内政策版本选表，RUL signoff-packet＋probe-layers §五）；
    红线四（RUL preflight-screws §三）：packet 档（现行 D1）包无签/驳/escalate 事件
            且非本批新建（is_committed 判 git HEAD，注入面供夹具）→ 红；
    红线五：签/驳事件引用的 packet_hash 不在包仓（指空）或事件体不合人签 schema → 红；
    红线六（RUL probe-layers §四）：带近邻处置的已签事件审计回放——与当前重算的
            近邻清单对表（夹具经 audit_face／audit_snap 注入世界，缺省盘上现况）；
            验单面＝包内冻结热集∪撤单生效集。
            身份漂移归因（RUL drift-attribution）：sim／确定提名不符不直接判红，先在
            已签包的身份变迁链里找路；成功落 drift_attributed 过程事件（record_attribution
            缺省＝仅生产台账写、夹具临时账本不写），失败才红并点名缺链。
    资产节（批 87）：core/law/assets.toml 逐条 vs 现盘与已签包——声明值、文件 sha、
            path、pointer 任一不符即「资产漂移」；声明 path／pointer 不在场即缺失（红）；
            尚无签核事件只报 unsigned（不红）。

    撤单（signoff_retracted）：被撤行不再计入红线一/二/三/五/六与热集对表
    （prev 物理链照验——行仍在链上）；红线四按未撤事件算已决。撤单引用不存在
    的行／重复撤同一行／撤单撤撤单／target 对不上被撤行 → 红（不生效）。
    """
    try:
        pol = policy if policy is not None else load_policy()
    except PolicyError as e:
        return [f"政策件不可载：{e}"], {"events": 0}
    if (page_face is not False and signoff_page_read_enabled()
            and _is_default_old_ledger(ledger_path)):
        # 页账体检（R115.2）：GRA-14 体检对象切到页账——不读旧签收台账。
        # （只对缺省旧台账收口；显式临时台账＝测试/沙箱本面照旧。
        #   page_face=False＝对账面显式走旧 check（page_shadow_reconcile 等——
        #   R115.2 豁免：对账/体检面可以读旧账）。
        # 旧台账六红线审计的是已封存的旧账（切前体检已核）；切后体检对象＝页账本。
        if not _page_root_configured():
            # R122.2：页账形态下页根缺席＝体检面无页根可审——明报红，不读旧面。
            # （旧面审计的是封存旧账，页里新签的它永远看不到——「空过」比红更危险。）
            from page_ledger.errors import PageLedgerError  # noqa: PLC0415
            raise PageLedgerError(
                "页账形态下体检面无页根可审（SIH_LEDGER_HOME 未设）——"
                "read_mode=page_ledger 时 check 只审页账（R102.1：不回退旧库）——"
                "设 SIH_LEDGER_HOME 指到页根（或改法源回 legacy）")
        return _check_from_pages(
            policy=pol, packet_dir=packet_dir, is_committed=is_committed,
            evidence_packet_dir=(evidence_packet_dir if evidence_packet_dir is not None
                                 else None),
            assets_path=assets_path, asset_root=asset_root)
    autos = auto_tiers(pol)
    evtiers = evidence_tiers(pol)
    fingerprints = known_fingerprints(pol)
    events, problems = load_events(ledger_path)
    # —— 授权状包仓（RUL sign-mandate）：human_signed 引用的 mp: 包在此解析 ——
    mandate_packets = _scan_mandate_packets()
    for ph, (tag, mdoc) in mandate_packets.items():
        problems += [f"授权状包 {tag}：{p}" for p in check_mandate_packet(mdoc, tag, pol)]
    ev_packets = _scan_packets(evidence_packet_dir if evidence_packet_dir is not None
                               else DEFAULT_EVIDENCE_PACKET_STORE)
    for ph, (tag, edoc) in ev_packets.items():
        problems += [f"证据包 {tag}：{p}" for p in check_evidence_packet_file(edoc, tag, pol)]
    # —— 撤单生效集（signoff_retracted 解析，tombstone）：被撤行不再计入台账红线
    #    与热集对表（行仍在、可追查）；不生效撤单（指空／重复撤／撤撤单／对不上）即红 ——
    retracted, retract_src, retract_fail = _resolve_retractions(events)
    problems += [retract_fail[i] for i in sorted(retract_fail)]
    drift_attr: list[dict] = []
    seen: dict[str, int] = {}
    prev = GENESIS
    n_auto = n_human = n_evidence = n_delegated = n_delegated_legacy = 0
    mandates, mandate_problems = load_mandates(mandate_ledger if mandate_ledger is not None
                                               else DEFAULT_MANDATE_LEDGER)
    problems += [f"授权状账本：{p}" for p in mandate_problems]
    mstate = mandate_state(mandates)
    for i, ev in enumerate(events):
        if i in retracted:
            # 已撤行：不再计入台账红线与热集对表；prev 物理链照验（行仍在链上，链不断）。
            if ev.get("prev") != prev:
                problems.append(f"#{i} prev 链断（已撤行仍在物理链上，链不断）")
            prev = ev.get("packet_hash")
            continue
        tag = f"#{i}"
        kind = ev.get("kind")
        if kind not in pol["policy"]["event_kinds"]:
            problems.append(f"{tag} 事件种类 {kind!r} 不在政策 event_kinds 闭集")
        # —— 红线一：政策引用对上盘上政策件（现版或修订链上的冻结版本）——
        pref = ev.get("policy")
        if not (isinstance(pref, dict) and pref.get("id") and pref.get("version")):
            problems.append(f"{tag} 事件无政策引用（缺 id 或版本）")
            schema = None
        else:
            schema = schema_for(pol, pref["version"])
            if pref["id"] != pol["policy"]["id"]:
                problems.append(f"{tag} 政策 id 对不上（签 {pref['id']}，盘 {pol['policy']['id']}）")
            if schema is None:
                problems.append(f"{tag} 政策版本对不上盘上政策件（签 {pref['version']}，"
                                f"盘 {pol['_version']}；修订链 "
                                f"{[s['fingerprint'] for s in pol.get('superseded', [])]}）")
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
        # —— 红线二之证据面（RUL signoff-scope-v2）：evidence_signed 只许 evidence 档、
        #    六件缺一即红、证据摘要与事件体重算不符即红 ——
        if kind == EVIDENCE_KIND:
            n_evidence += 1
            tier = ev.get("tier")
            t = evtiers.get(tier)
            if t is None:
                problems.append(f"{tag} 档位 {tier!r} 非 evidence 档却出现 evidence_signed"
                                f"（政策 evidence 档＝{sorted(evtiers)}）")
            else:
                allowed = set(t.get("allowed_change_kinds", []))
                for ch in ev.get("changes", []) if isinstance(ev.get("changes"), list) else []:
                    bad = set(ch.get("kinds", [])) - allowed
                    if bad:
                        problems.append(f"{tag} 变更种类越档：{ch.get('fact_id')} "
                                        f"{sorted(bad)} 不在 {tier} 容许 {sorted(allowed)}")
            if ev.get("disposition") != "evidence":
                problems.append(f"{tag} disposition 非 evidence 却 evidence_signed")
            if set(ev) != EVIDENCE_EVENT_KEYS:
                problems.append(f"{tag} evidence_signed 事件体不合 schema（字段闭集 "
                                f"{sorted(EVIDENCE_EVENT_KEYS)}，实际 {sorted(ev)}）")
            evd = ev.get("evidence")
            if not (isinstance(evd, dict)
                    and isinstance(evd.get("items"), dict)
                    and set(evd["items"]) == set(EVIDENCE_ITEMS)):
                problems.append(f"{tag} 证据包不合 schema（items 须恰为六件 "
                                f"{list(EVIDENCE_ITEMS)}）")
            else:
                if evd.get("missing"):
                    problems.append(f"{tag} 证据包缺件却仍落 evidence_signed："
                                    f"{evd.get('missing')}（缺一不签）")
                bad_items = [k for k in EVIDENCE_ITEMS
                             if not (isinstance(evd["items"][k], dict)
                                     and evd["items"][k].get("ok"))]
                if bad_items:
                    problems.append(f"{tag} 证据包有件不 ok 却仍落账：{bad_items}（fail-closed）")
                if evd.get("digest") != "ed:" + sha16(_canon(evd["items"])):
                    problems.append(f"{tag} 证据摘要与重算不符（包内任一件被改或哈希伪造）")
            b = ev.get("basis")
            if not (isinstance(b, dict) and isinstance(b.get("facts"), int)
                    and isinstance(b.get("identities_stable"), int)
                    and isinstance(b.get("evidence_digest"), str)):
                problems.append(f"{tag} 事件体不合 schema（basis 缺 facts／identities_stable/"
                                f"evidence_digest）")
            chs = ev.get("changes")
            if not (isinstance(chs, list)
                    and all(isinstance(c, dict) and c.get("fact_id")
                            and isinstance(c.get("kinds"), list) for c in chs)):
                problems.append(f"{tag} 事件体不合 schema（changes 缺 fact_id／kinds）")
        # —— 代签（RUL sign-mandate）：delegated_signed 只许授权范围内的包；
        #    内容类七件全过、四类禁区未触碰；事件可回溯授权状 ——
        if kind == DELEGATED_KIND:
            n_delegated += 1
            tier = ev.get("tier")
            allowed_tier = (tier in evtiers or tier in packet_tiers(pol))
            if not allowed_tier:
                problems.append(f"{tag} 档位 {tier!r} 非 evidence／packet 档却出现 delegated_signed")
            if ev.get("disposition") not in ("evidence", "packet"):
                problems.append(f"{tag} delegated_signed disposition 非 evidence／packet")
            evd = ev.get("evidence")
            expected = DELEGATED_EVENT_KEYS if evd is not None else DELEGATED_BASE_KEYS
            # 历史代签行（mandate_id 入 schema 之前签的）无该键：显式豁免并注 legacy，
            # 不追改旧行（append-only 冻结闭集）；缺键之外字段仍须逐键对上。
            legacy_expected = (LEGACY_DELEGATED_EVENT_KEYS if evd is not None
                               else LEGACY_DELEGATED_BASE_KEYS)
            is_legacy = "mandate_id" not in ev and set(ev) == legacy_expected
            if is_legacy:
                n_delegated_legacy += 1
            elif set(ev) != expected:
                problems.append(f"{tag} delegated_signed 事件体不合 schema（字段闭集 "
                                f"{sorted(expected)}，实际 {sorted(ev)}）")
            mref = ev.get("mandate")
            if not (isinstance(mref, dict) and mref.get("id") in mstate):
                problems.append(f"{tag} delegated_signed 的 mandate 指空（授权状不在账）")
            else:
                st = mstate[mref["id"]]
                g = st["grant"]
                if not is_legacy and ev.get("mandate_id") != mref["id"]:
                    problems.append(f"{tag} delegated_signed 的 mandate_id 与 mandate.id 不符"
                                    f"（{ev.get('mandate_id')!r} ≠ {mref['id']}）")
                if ev.get("actor") != g["delegate"]:
                    problems.append(f"{tag} delegated_signed actor 非授权状 delegate")
                if tier not in g["scope"]:
                    problems.append(f"{tag} delegated_signed 越界：档 {tier} 不在 {g['scope']}")
                sigs = _packet_signals(ev)
                out = sorted(sigs - set(g["signals"]))
                if out:
                    problems.append(f"{tag} delegated_signed 越界：信号 {out} 不在 {g['signals']}")
                if sigs & {"axioms_changed", "contexts_changed"}:
                    unnamed = sorted(_axiom_ids_in(ev) - set(g["axioms"]))
                    if unnamed:
                        problems.append(f"{tag} delegated_signed 动公理未点名 {unnamed}")
            if evd is not None:
                if not (isinstance(evd, dict) and isinstance(evd.get("items"), dict)
                        and set(evd["items"]) == set(EVIDENCE_ITEMS)):
                    problems.append(f"{tag} delegated_signed 证据包不合 schema（须恰为七件）")
                else:
                    if evd.get("missing"):
                        problems.append(f"{tag} 证据包缺件却仍落 delegated_signed："
                                        f"{evd.get('missing')}（缺一不签）")
                    bad_items = [k for k in EVIDENCE_ITEMS
                                 if not (isinstance(evd["items"][k], dict)
                                         and evd["items"][k].get("ok"))]
                    if bad_items:
                        problems.append(f"{tag} 证据包有件不 ok 却仍落账：{bad_items}")
                    if evd.get("digest") != "ed:" + sha16(_canon(evd["items"])):
                        problems.append(f"{tag} 证据摘要与重算不符")
                digest = (evd or {}).get("digest") if isinstance(evd, dict) else None
                if not isinstance(digest, str) or ev.get("packet_hash") != _evidence_hash(
                        ev.get("policy"), ev.get("tier"), ev.get("disposition"),
                        ev.get("basis"), ev.get("changes"), digest):
                    problems.append(f"{tag} delegated_signed packet_hash 与证据事件体重算不符")
        # —— 红线三：packet_hash 查重（裁决事件面：人签/驳与 auto 签）、（auto_signed）重算、prev 链 ——
        ph = ev.get("packet_hash")
        if kind in HUMAN_KINDS or kind in ("auto_signed", EVIDENCE_KIND, DELEGATED_KIND):
            # 一包一决只对裁决事件；过程事件（blocked/escalated）可多条（回炉重签合法）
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
        elif kind == EVIDENCE_KIND:
            # 证据事件哈希绑六件摘要：重算须对得上（证据摘要在上面已对表）
            digest = ((ev.get("evidence") or {}).get("digest")
                      if isinstance(ev.get("evidence"), dict) else None)
            if not isinstance(digest, str) or ph != _evidence_hash(
                    ev.get("policy"), ev.get("tier"), ev.get("disposition"),
                    ev.get("basis"), ev.get("changes"), digest):
                problems.append(f"{tag} packet_hash 与重算不符（证据事件体被改或哈希伪造）")
        elif kind in HUMAN_KINDS:
            # —— 红线五前半：人签事件体 schema（按政策版本选闭集）——
            n_human += 1
            allowed_keys = (schema["human_keys"] if schema else [HUMAN_EVENT_BASE_KEYS])
            if set(ev) not in [set(k) for k in allowed_keys]:
                ver_tag = (pref.get("version", "?")[:11] + "…"
                           if isinstance(pref, dict) and isinstance(pref.get("version"), str)
                           else "?")
                problems.append(f"{tag} {kind} 事件体不合 schema（{ver_tag} 口径容许 "
                                f"{[sorted(k) for k in allowed_keys]}，实际 {sorted(ev)}）")
            if not str(ev.get("signer", "")).strip():
                problems.append(f"{tag} {kind} 缺签名人")
            if kind == "signoff_rejected" and not str(ev.get("reason", "")).strip():
                problems.append(f"{tag} signoff_rejected 缺理由")
            if kind == "human_signed" and "neighbors" in ev:
                bad_disp = [d for d in ev["neighbors"]
                            if not (isinstance(d, dict) and d.get("fid")
                                    and d.get("action") in NEIGHBOR_ACTIONS
                                    and isinstance(d.get("why", ""), str))]
                if bad_disp:
                    problems.append(f"{tag} human_signed 处置体不合 schema（{bad_disp[:1]}："
                                    f"须 {{fid, action∈{sorted(NEIGHBOR_ACTIONS)}, why}}）")
        elif kind in PROCESS_KINDS:
            # —— 过程事件 schema（withdraw 中断／escalate 转人裁，RUL probe-layers §三）——
            if schema is None or set(ev) != set(PROCESS_EVENT_KEYS):
                problems.append(f"{tag} {kind} 事件体不合 schema（字段闭集 "
                                f"{sorted(PROCESS_EVENT_KEYS)}，实际 {sorted(ev)}）")
            if not str(ev.get("signer", "")).strip():
                problems.append(f"{tag} {kind} 缺签名人")
            if not str(ev.get("reason", "")).strip():
                problems.append(f"{tag} {kind} 缺理由")
        elif kind == VOLUNTARY_KIND:
            # —— 自愿处置事件 schema（RUL probe-trigger-relative）：与过程事件同字段闭集 ——
            if schema is None or set(ev) != set(VOLUNTARY_EVENT_KEYS):
                problems.append(f"{tag} {kind} 事件体不合 schema（字段闭集 "
                                f"{sorted(VOLUNTARY_EVENT_KEYS)}，实际 {sorted(ev)}）")
            if not str(ev.get("signer", "")).strip():
                problems.append(f"{tag} {kind} 缺签名人")
            if not str(ev.get("reason", "")).strip():
                problems.append(f"{tag} {kind} 缺理由")
        elif kind == DRIFT_KIND:
            # —— 身份漂移归因过程事件（RUL drift-attribution）：不是裁决，可多条 ——
            if set(ev) != set(DRIFT_EVENT_KEYS):
                problems.append(f"{tag} {kind} 事件体不合 schema（字段闭集 "
                                f"{sorted(DRIFT_EVENT_KEYS)}，实际 {sorted(ev)}）")
            if not str(ev.get("signer", "")).strip():
                problems.append(f"{tag} {kind} 缺归因执行人")
            if not str(ev.get("reason", "")).strip():
                problems.append(f"{tag} {kind} 缺理由（须写明包／公式／身份变迁）")
            d = ev.get("drift")
            if not (isinstance(d, dict) and isinstance(d.get("fact_id"), str)
                    and isinstance(d.get("from"), str) and isinstance(d.get("to"), str)
                    and isinstance(d.get("chain"), list) and d["chain"]):
                problems.append(f"{tag} {kind} 归因体不合形"
                                f"（须 {{fact_id, from, to, chain[]}}，chain 非空）")
        if ev.get("prev") != prev:
            problems.append(f"{tag} prev 链断（对不上前一事件 packet_hash／签前账本头）")
        prev = ph
    # —— 红线三·包仓面：逐包四查（篡改包内任一字段必红其一）——
    packet_problems, n_packets = check_packets(packet_dir, pol)
    problems += packet_problems
    # —— 红线四／五（RUL preflight-screws §三＋probe-layers §三）：D1 收签流 ——
    store = packet_dir if packet_dir is not None else packet_store(pol)
    packets = _scan_packets(store)
    committed = is_committed if is_committed is not None else _git_committed
    decided = {events[j].get("packet_hash") for j, ev in enumerate(events)
               if j not in retracted
               and (ev.get("kind") in HUMAN_KINDS or ev.get("kind") == "neighbor_escalated")}
    # 红线五后半：签/驳/过程事件指空（引用的 packet_hash 不在包仓）。已撤行不计
    # （撤一条指空行是合法治理）；撤单自身的 packet_hash 继承自被撤行，包仓在否不由撤单背书。
    for i, ev in enumerate(events):
        if i in retracted or ev.get("kind") == RETRACT_KIND:
            continue
        if (ev.get("kind") in HUMAN_KINDS or ev.get("kind") in PROCESS_KINDS
                or ev.get("kind") == VOLUNTARY_KIND or ev.get("kind") == DELEGATED_KIND) \
                and ev.get("packet_hash") not in packets \
                and ev.get("packet_hash") not in ev_packets \
                and ev.get("packet_hash") not in mandate_packets:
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
                        f"{'、'.join(unsigned_old)}（人点头入台账：signoff.py sign/reject；"
                        f"escalate 转待人裁亦豁免）")
    # —— 身份漂移归因图（RUL drift-attribution）：来源＝已成仓库（human_signed／
    #    evidence_signed／delegated_signed，撤单行不计）的身份记录；未签包不入图
    #    （未签改动不构成归因；被拒签的代签不落账，故也不入图）。——
    drift_sources: dict = {**packets, **ev_packets}
    drift_edges = drift_edges_from(signed_drift_docs(events, drift_sources, retracted),
                                   include_docs=drift_include or ())
    # —— 红线六（RUL probe-layers §四）：现版包的已签事件审计回放（与当前重算对表）——
    # 触发面＝事件的包是现版政策产的（带近邻节）；事件带没带处置都要审——带没带由
    # 现算热集说了算（漏处置正是型一要抓的）。修订链上老包老签按其年代口径，不追改。
    # 验单面＝包内冻结热集∪撤单生效集：被撤行不对表（自愿行撤后不再计数）。
    n_audited = 0
    n_voluntary = 0
    n_vol_items = 0
    sys.path.insert(0, str(PY))
    import eyes as eyes_mod
    import probe

    # 本次 check 的纯读输入只装载一次；下一次 check 重新读盘。这里绝不缓存 session：
    # EyesSession.state 会记录缺席／拒用且带粘滞性，每个事件、每次双跑都须独立新开。
    audit_symbol_names: set[str] | None = None
    audit_term_data = None
    audit_eye_policy: dict | None = None
    audit_eye_policy_error: str | None = None
    for i, ev in enumerate(events):
        if i in retracted or ev.get("kind") not in ("human_signed", VOLUNTARY_KIND):
            continue
        found = packets.get(ev.get("packet_hash"))
        if found is None:
            continue            # 指空已由红线五红过，不重复报
        _ptag, pdoc = found
        if _asset_change(pdoc) is not None:
            continue        # 资产包无公式面，不走近邻审计（资产漂移另在资产节查）
        nb_doc = pdoc.get("neighbors")
        if not (isinstance(nb_doc, dict) and nb_doc.get("sim") is not None):
            continue        # 近邻前的五件套老包无近邻面，审计无从重算（老包老签按其年代口径）
        if (pdoc.get("policy", {}).get("version") != pol["_version"]
                and not (isinstance(nb_doc.get("eyes"), list) and nb_doc["eyes"])):
            continue        # 眼睛插座前的老包（无清单）：按签发年代口径，不追改
        if ev.get("kind") == VOLUNTARY_KIND:
            if audit_symbol_names is None:
                audit_symbol_names = probe.load_symbol_names()
            if audit_term_data is None:
                audit_term_data = probe.load_terms()
            n_voluntary += 1
            n_vol_items += len(ev.get("neighbors") or [])
            problems += [f"红线六·自愿#{i} {m}" for m in
                         audit_voluntary(ev, pdoc, pol,
                                         symbol_names=audit_symbol_names,
                                         term_data=audit_term_data)]
            continue
        if audit_eye_policy is None and audit_eye_policy_error is None:
            try:
                audit_eye_policy = eyes_mod.load_policy()
            except eyes_mod.EyeError as e:
                audit_eye_policy_error = str(e)
        if audit_eye_policy_error is not None:
            n_audited += 1
            tag = str(ev.get("packet_hash", "?"))[:14]
            problems.append(f"红线六·#{i} 事件 {tag} 眼睛政策不可载："
                            f"{audit_eye_policy_error}")
            continue
        if audit_symbol_names is None:
            audit_symbol_names = probe.load_symbol_names()
        if audit_term_data is None:
            audit_term_data = probe.load_terms()
        if audit_snap is None:
            audit_snap = repo_snapshot()
        n_audited += 1
        problems += [f"红线六·#{i} {m}" for m in
                     audit_neighbors(ev, pdoc, pol,
                                     face=audit_face, snap=audit_snap,
                                     identity_map=_packet_identity_map(pdoc),
                                     drift_edges=drift_edges,
                                     attributions=drift_attr,
                                     audited_tag=f"#{i}·{_ptag}",
                                     symbol_names=audit_symbol_names,
                                     term_data=audit_term_data,
                                     eye_policy=audit_eye_policy)]
    # —— 资产声明 vs 现盘（批 87）：逐条 ok／drift／missing／unsigned ——
    # 声明件本身不可载、声明 path／pointer 不在场、签后文件或字段变了 → 进红单；
    # 尚无签核事件只报 unsigned，不红（资产可以先声明后签）。
    asset_problems, asset_rows = check_assets(
        declaration_path=assets_path, ledger_path=ledger_path,
        packet_dir=packet_dir, policy=pol, root=asset_root,
        page_face=page_face)
    problems += asset_problems
    asset_counts = {"total": len(asset_rows)}
    for status in ("signed", "drift", "missing", "unsigned"):
        asset_counts[status] = sum(1 for row in asset_rows if row["status"] == status)
    asset_counts["rows"] = asset_rows
    asset_counts["problems"] = asset_problems
    # —— 归因落账（RUL drift-attribution §三）：有归因才追加，且幂等（同 fact/from/to
    #    已有行即跳过）。生产台账默认写；夹具临时账本默认不写（record_attribution 可覆盖）。——
    do_record = (record_attribution if record_attribution is not None
                 else ledger_path == DEFAULT_LEDGER)
    n_drift_recorded = 0
    if do_record and drift_attr:
        n_drift_recorded = record_drift_events(ledger_path, drift_attr, pol, events)
    stats = {"events": len(events) + n_drift_recorded, "auto_signed": n_auto,
             "evidence_signed": sum(1 for j, e in enumerate(events)
                                    if j not in retracted
                                    and e.get("kind") == EVIDENCE_KIND),
             "delegated_signed": sum(1 for j, e in enumerate(events)
                                     if j not in retracted
                                     and e.get("kind") == DELEGATED_KIND),
             "delegated_legacy": n_delegated_legacy,
             "mandates": len(mstate),
             "human_signed": sum(1 for j, e in enumerate(events)
                                 if j not in retracted
                                 and e.get("kind") == "human_signed"),
             "signoff_rejected": sum(1 for j, e in enumerate(events)
                                     if j not in retracted
                                     and e.get("kind") == "signoff_rejected"),
             "signoff_blocked_neighbor": sum(1 for j, e in enumerate(events)
                                             if j not in retracted
                                             and e.get("kind") == "signoff_blocked_neighbor"),
             "neighbor_escalated": sum(1 for j, e in enumerate(events)
                                       if j not in retracted
                                       and e.get("kind") == "neighbor_escalated"),
             "neighbor_disposition": n_voluntary,
             "drift_attributed": sum(1 for j, e in enumerate(events)
                                     if j not in retracted
                                     and e.get("kind") == DRIFT_KIND)
                                + n_drift_recorded,
             "signoff_retracted": len(retract_src),
             "retracted_lines": len(retracted),
             "voluntary_items": n_vol_items,
             "neighbor_audited": n_audited,
             "superseded_chain": [s["fingerprint"] for s in pol.get("superseded", [])],
             "auto_tiers": sorted(autos), "packet_tiers": sorted(ptiers),
             "evidence_tiers": sorted(evtiers),
             "policy_version": pol["_version"],
             "packets": n_packets, "packet_store": pol["packet"]["store"],
             "assets": asset_counts}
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
    import os as _os
    _saved = _os.environ.get("SIH_EYE_OFFLINE")
    _os.environ["SIH_EYE_OFFLINE"] = "1"   # 夹具隔离（D21 附）：网络眼缺席，不烧真钱不碰私货
    try:
        return _fixtures_inner(pol)
    finally:
        if _saved is None:
            _os.environ.pop("SIH_EYE_OFFLINE", None)
        else:
            _os.environ["SIH_EYE_OFFLINE"] = _saved


def _fixtures_inner(pol: dict) -> list[tuple[str, bool, str]]:
    import copy
    import tempfile

    out: list[tuple[str, bool, str]] = []

    def rec(name: str, ok, detail: str = "") -> None:
        out.append((name, bool(ok), str(detail)))

    def hot_disps(packet: dict, why: str = "量化论域不同：夹具按符号面分条，非同一断言") -> list[dict]:
        """按包内热集（eye 面 row.hot；老形退相对口径）给全部热集条目生成 distinct 处置。"""
        got: list[dict] = []
        for row in packet["neighbors"]["by_fact"]:
            if isinstance(row.get("hot"), list) and row["hot"]:
                for h in row["hot"]:
                    got.append({"fid": h["fid"], "action": "distinct", "why": why})
            else:
                for fid in _hot_entries(row["entries"], pol["neighbors"]["hot_topk"],
                                        pol["neighbors"]["floor_sim"]):
                    got.append({"fid": fid, "action": "distinct", "why": why})
        return got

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

    # —— 六件套正例：D0 包（纯 gloss 改动）各件齐、判据来自政策件 ——
    packet0 = build_packet(before, after, cls, pol)
    sections_present = all(k in packet0 for k in PACKET_SECTIONS)
    rec("六件套正例·D0 包五件齐（字段闭集与政策双面绑）",
        sections_present and set(packet0) == PACKET_FIELDS
        and sorted(pol["packet"]["sections"]) == sorted(PACKET_SECTIONS),
        f"字段 {sorted(set(packet0) ^ PACKET_FIELDS)}")
    rec("六件套正例·D0 震不到下游（波及闭包如实为空）",
        packet0["blast_closure"] == [], str(packet0["blast_closure"]))
    lint0 = packet0["gloss_lint"]
    rec("六件套正例·人话 lint 逐条（改动的 GRA-02 过三前哨）",
        len(lint0) == 1 and lint0[0]["fact_id"] == "GRA-02" and lint0[0]["ok"],
        _canon(lint0))
    rec("六件套正例·RT 四检零红（入库后状态快照）",
        not packet0["rt_four_check"]["problems"],
        "；".join(packet0["rt_four_check"]["problems"][:3]))
    rec("六件套正例·查重比对不扫纯 gloss 改动（无血不动刀）",
        packet0["dedup_scan"] == [], str(packet0["dedup_scan"]))
    rec("六件套正例·双哈希可重算（同料两包字节同）",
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

    # —— 六件套落包正负例：包仓四查（红线三包面，全部临时目录，不碰生产包仓）——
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
    # 注：新增公式自 P0.5 起判 E1（evidence 机器签），本块的 D1 包只用于**验人签收签流
    #     与包面四查的机械面**——把包改为 D1/packet 档并重算哈希（签核流夹具，非编造政策）。
    after_add = copy.deepcopy(before)
    after_add["facts"]["EVI-98"] = {                       # 仅新增一条 → E1（处置 evidence）
        "expression": "a = a", "axiom_context": [], "derived_from": [],
        "identity": "si:" + "a" * 16, "tier": "alpha_normalized",
        "label": "测试新增", "gloss": "测试用新增公式，收签流夹具。"}
    cls_add = classify(before, after_add, pol)
    rec("E1 正例·仅新增公式判 E1（处置 evidence，不再人签）",
        cls_add["tier"] == "E1" and cls_add["disposition"] == "evidence",
        f"tier={cls_add['tier']} disposition={cls_add['disposition']}")
    packet1 = build_packet(before, after_add, cls_add, pol)
    packet1["tier"], packet1["disposition"] = "D1", "packet"   # 收签流机械面夹具
    packet1["packet_hash"] = _packet_hash(_hashed_body(
        packet1["policy"], packet1["tier"], packet1["disposition"],
        packet1["basis"], packet1["changes"]))
    packet1["content_hash"] = _content_hash(packet1)
    ph1 = packet1["packet_hash"]
    rec("六件套正例·D1 包带近邻节（probe 漏斗现算、带铭牌、L4/L5 合并 topk）",
        isinstance(packet1["neighbors"], dict)
        and packet1["neighbors"]["sim"].startswith("sim:")
        and packet1["neighbors"]["topk"] == pol["neighbors"]["topk"]
        and [r["fact_id"] for r in packet1["neighbors"]["by_fact"]] == ["EVI-98"]
        and all(set(e) == {"fid", "layer", "sim"}
                for r in packet1["neighbors"]["by_fact"] for e in r["entries"]),
        _canon(packet1["neighbors"])[:160])
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        store = td / "signoff-packets"
        store.mkdir(parents=True, exist_ok=True)
        (store / "D1-FIXTURE.json").write_text(
            json.dumps(packet1, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        led = td / "signoffs.ndjson"
        r_nodisp = sign_packet(ph1, by="夹具签名人", reason="缺处置", ledger_path=led,
                               policy=pol, packet_dir=store, snap=after_add)
        rec("D1 负例·近邻前 hot_topk 名缺处置即拒签（相对口径每次都开火）",
            r_nodisp["decision"] == "REFUSED" and not led.exists(), r_nodisp.get("reason", ""))
        rec("补处置一等动作·拒签带待补清单（pending：fid＋出处包内热集/现算热集）",
            r_nodisp["decision"] == "REFUSED"
            and bool(r_nodisp.get("pending"))
            and all(p.get("src") in ("包内热集", "现算热集") for p in r_nodisp["pending"]),
            _canon(r_nodisp.get("pending", []))[:120])
        disps1 = hot_disps(packet1)
        r = sign_packet(ph1, by="夹具签名人", reason="D1 收签流正例：人签落账", ledger_path=led,
                        policy=pol, packet_dir=store, snap=after_add,
                        dispositions=disps1)
        rec("D1 正例·sign 落 human_signed（一行、字段闭集、无时间戳无随机）",
            r["decision"] == "SIGNED" and led.exists()
            and len(led.read_text(encoding="utf-8").splitlines()) == 1
            and set(r["event"]) == HUMAN_EVENT_NEIGHBOR_KEYS
            and r["event"]["kind"] == "human_signed",
            r.get("reason", ""))
        rec("D1 正例·热集处置全文进事件（前 hot_topk 名逐条）",
            r["decision"] == "SIGNED" and len(r["event"].get("neighbors", [])) == len(disps1) > 0,
            f"处置 {len(r.get('event', {}).get('neighbors', []))} 条")
        p, _st = check(led, pol, store, is_committed=lambda _rel: False,
                       audit_snap=after_add)
        rec("D1 正例·签过之后六红线零（新包豁免不启用）", not p, "；".join(p[:3]))
        r2 = sign_packet(ph1, by="夹具签名人", reason="再签一次", ledger_path=led,
                         policy=pol, packet_dir=store, snap=after_add)
        dup = td / "dup.ndjson"
        dup.write_text(led.read_text(encoding="utf-8")
                       + _canon({**r["event"], "prev": r["event"]["packet_hash"]}) + "\n",
                       encoding="utf-8")      # 强行再落一条同包事件（伪造重复）
        p2, _st2 = check(dup, pol, store, is_committed=lambda _rel: False,
                         audit_snap=after_add)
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
        packet_old["tier"], packet_old["disposition"] = "D1", "packet"  # 收签流机械面夹具
        packet_old["packet_hash"] = _packet_hash(_hashed_body(
            packet_old["policy"], packet_old["tier"], packet_old["disposition"],
            packet_old["basis"], packet_old["changes"]))
        packet_old["content_hash"] = _content_hash(packet_old)
        (store / "D1-OLD.json").write_text(
            json.dumps(packet_old, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        p_old, _st_old = check(led, pol, store, is_committed=lambda _rel: True)
        rec("红线四可杀·老包无签/驳事件即红（非本批新建）",
            any("无签/驳事件" in x and "D1-OLD" in x for x in p_old), "；".join(p_old[:3]))
        r_old = sign_packet(packet_old["packet_hash"], by="夹具签名人",
                            reason="补签老包", ledger_path=led, policy=pol, packet_dir=store,
                            snap=after_old, dispositions=hot_disps(packet_old))
        p_old2, _st_old2 = check(led, pol, store, is_committed=lambda _rel: True,
                                 audit_snap=after_old)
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
        # 红线一可杀·修订链外版本：伪造链外政策版本的人签事件 → 红
        offchain = _canon({"kind": "human_signed",
                           "policy": {"id": pol["policy"]["id"], "version": "sp:aaaaaaaa00000000"},
                           "packet_hash": ph1, "signer": "链外", "reason": "修订链外负例",
                           "prev": GENESIS})
        chain_led = td / "offchain.ndjson"
        chain_led.write_text(offchain + "\n", encoding="utf-8")
        p_off, _st_off = check(chain_led, pol, store, is_committed=lambda _rel: True)
        rec("红线一可杀·政策版本不在现版也不在修订链即红",
            any("政策版本对不上" in x for x in p_off), "；".join(p_off[:3]))
        # 修订链过渡正例：老版口径的包（五件套无近邻节）按其版本冻结闭集四查零红
        legacy = copy.deepcopy(packet1)
        del legacy["neighbors"]
        del legacy["basis"]["neighbors_digest"]
        legacy["policy"] = {"id": pol["policy"]["id"],
                            "version": pol["superseded"][0]["fingerprint"]}
        legacy["packet_hash"] = _packet_hash(_hashed_body(
            legacy["policy"], legacy["tier"], legacy["disposition"],
            legacy["basis"], legacy["changes"]))
        legacy["content_hash"] = _content_hash(legacy)
        (store / "D1-LEGACY.json").write_text(
            json.dumps(legacy, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        p_leg, _st_leg = check(led, pol, store, is_committed=lambda _rel: False)
        rec("修订链正例·老版包按冻结闭集四查零红（存量 24 包零追改同机理）",
            not any("D1-LEGACY" in x for x in p_leg), "；".join(x for x in p_leg if "D1-LEGACY" in x)[:120])
        tampered_legacy = copy.deepcopy(legacy)
        tampered_legacy["neighbors"] = {"sim": "sim:x", "topk": 8, "by_fact": []}
        (store / "D1-LEGACY-BAD.json").write_text(_canon(tampered_legacy), encoding="utf-8")
        p_leg2, _st_leg2 = check(led, pol, store, is_committed=lambda _rel: False)
        rec("修订链可杀·老版包越其冻结闭集即红（塞近邻节）",
            any("D1-LEGACY-BAD" in x and "字段不符闭集" in x for x in p_leg2),
            "；".join(x for x in p_leg2 if "D1-LEGACY-BAD" in x)[:120])
        # auto 档包不对口：D0 包（若在仓）不收人签——用真 D0 包构造
        (store / "D0-FIXTURE.json").write_text(
            json.dumps(packet0, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        r6 = sign_packet(packet0["packet_hash"], by="夹具签名人", reason="auto 档不走着路",
                         ledger_path=led, policy=pol, packet_dir=store)
        rec("D1 负例·auto 档包拒签（处置不对口：auto 机器自签、ruling 走裁定）",
            r6["decision"] == "REFUSED" and "处置非 packet" in r6.get("reason", ""),
            r6.get("reason", ""))

    # —— 内容类机器签正负例（RUL signoff-scope-v2）：符号／种类／词册判 E1；
    #    证据包六件缺一不签；方向类改动仍走人签档。全程内存夹具＋临时台账 ——
    if before["symbols"]:
        sym_name = sorted(before["symbols"])[0]
        after_sym = copy.deepcopy(before)
        srow = dict(after_sym["symbols"][sym_name])
        srow["type"] = "" if str(srow.get("type", "")).strip() else "count"
        after_sym["symbols"][sym_name] = srow
    else:                                        # 盘上无符号表：内存造一条
        after_sym = copy.deepcopy(before)
        after_sym["symbols"] = {"FIXTURE-SYM": {"name": "FIXTURE-SYM", "type": "count",
                                                "term": "", "status": "proposed"}}
    cls_sym = classify(before, after_sym, pol)
    rec("E1 正例·符号 type 变判 E1（处置 evidence，不走人签）",
        cls_sym["tier"] == "E1" and cls_sym["disposition"] == "evidence",
        f"tier={cls_sym['tier']} disposition={cls_sym['disposition']}")
    rec("E1 正例·符号变不再被 D0 吞掉（D0 的 all_absent 覆盖内容信号）",
        cls_sym["signals"].get("symbols_changed") is True
        and cls_sym["tier"] != "D0", str(cls_sym["signals"]))

    after_sort = copy.deepcopy(before)
    if after_sort.get("sorts"):
        sn = sorted(after_sort["sorts"])[0]
        srt = dict(after_sort["sorts"][sn])
        srt["meaning"] = str(srt.get("meaning", "")) + "（夹具改一字的种类说明）"
        after_sort["sorts"][sn] = srt
    else:
        after_sort["sorts"] = {"fixturesort": {"name": "fixturesort"}}
    cls_sort = classify(before, after_sort, pol)
    rec("E1 正例·种类表变判 E1（处置 evidence）",
        cls_sort["tier"] == "E1" and cls_sort["signals"].get("sorts_changed") is True,
        f"tier={cls_sort['tier']}")

    after_term = copy.deepcopy(before)
    if after_term.get("term_table"):
        tid = sorted(after_term["term_table"])[0]
        tr = dict(after_term["term_table"][tid])
        tr["definition"] = str(tr.get("definition", "")) + "（夹具改一字的词条释义）"
        after_term["term_table"][tid] = tr
    else:
        after_term["term_table"] = {"fixtureterm": {"id": "fixtureterm", "cn": "夹具词"}}
    cls_term = classify(before, after_term, pol)
    rec("E1 正例·词册变判 E1（处置 evidence）",
        cls_term["tier"] == "E1" and cls_term["signals"].get("terms_changed") is True,
        f"tier={cls_term['tier']}")

    def _w_ok(_b, _a, _aff):
        return {"ok": True, "rows": [], "missing": []}

    def _d_ok(_a, _aff):
        return {"ok": True, "edges": [], "red": []}

    def _l_ok():
        return {"ok": True, "degrade": 7, "typed_books": [], "fallback_books": [],
                "legacy_books": []}

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        led = td / "evidence.ndjson"
        r_ev = sign_evidence(before, after_sym, pol, led, witness_runner=_w_ok,
                             derive_runner=_d_ok, lean_runner=_l_ok, rebases=[])
        rec("E1 正例·证据包六件全过 → evidence_signed 落账（一行、无时间戳无随机）",
            r_ev["decision"] == "SIGNED"
            and r_ev["event"]["kind"] == EVIDENCE_KIND
            and set(r_ev["event"]) == EVIDENCE_EVENT_KEYS
            and not r_ev["event"]["evidence"]["missing"]
            and len(led.read_text(encoding="utf-8").splitlines()) == 1,
            r_ev.get("reason", ""))
        rec("E1 正例·语义差异摘要人可读（改了哪条、从什么改成什么）",
            bool(r_ev["packet"]["evidence"]["items"]["semantic_diff"]["lines"]),
            str(r_ev["packet"]["evidence"]["items"]["semantic_diff"]["lines"])[:120])
        p_ev, st_ev = check(led, pol, is_committed=lambda _rel: False)
        rec("E1 正例·六红线零（evidence 事件自洽）", not p_ev, "；".join(p_ev[:3]))
        rec("E1 正例·stats 报 evidence_signed 计数",
            st_ev.get("evidence_signed") == 1
            and st_ev.get("evidence_tiers") == ["E1", "E2"],
            f"{st_ev.get('evidence_signed')}／{st_ev.get('evidence_tiers')}")

        # 负例①：见证双向缺件 → 不签、零落账
        led1 = td / "ev-miss1.ndjson"
        r1 = sign_evidence(before, after_sym, pol, led1,
                           witness_runner=lambda _b, _a, _aff: {"ok": False, "rows": [],
                                                                "missing": ["FIXTURE"]},
                           derive_runner=_d_ok, lean_runner=_l_ok, rebases=[])
        rec("E1 负例·证据缺第①件（见证双向）即不签且零落账",
            r1["decision"] == "REFUSED" and "①" in r1.get("reason", "")
            and "missing" in r1 and not led1.exists(), r1.get("reason", ""))

        # 负例②：推导边反例搜索有红 → 不签、零落账
        led2 = td / "ev-miss2.ndjson"
        r2 = sign_evidence(before, after_sym, pol, led2, witness_runner=_w_ok,
                           derive_runner=lambda _a, _aff: {"ok": False, "edges": [],
                                                           "red": ["FIXTURE-EDGE"]},
                           lean_runner=_l_ok, rebases=[])
        rec("E1 负例·证据缺第②件（推导边反例有红）即不签且零落账",
            r2["decision"] == "REFUSED" and "②" in r2.get("reason", "")
            and not led2.exists(), r2.get("reason", ""))

        # 负例③：lean 语义档算不了／不绿 → 不签、零落账
        led3 = td / "ev-miss3.ndjson"
        r3 = sign_evidence(before, after_sym, pol, led3, witness_runner=_w_ok,
                           derive_runner=_d_ok,
                           lean_runner=lambda: {"ok": False, "reason": "夹具：lean 算不了"},
                           rebases=[])
        rec("E1 负例·证据缺第③件（lean 语义档不绿）即不签且零落账",
            r3["decision"] == "REFUSED" and "③" in r3.get("reason", "")
            and not led3.exists(), r3.get("reason", ""))

        # 新增条文＝改数学模型书（用户口径延伸）：走 E1 证据签，不再 packet／人点头。
        def _e_ok(_a, _aff, _add):
            return {"ok": True, "rows": [], "count": 0, "missing_added": []}

        led4 = td / "ev-add.ndjson"
        r_add = sign_evidence(before, after_add, pol, led4, witness_runner=_w_ok,
                              derive_runner=_d_ok, lean_runner=_l_ok, rebases=[],
                              expected_false_runner=_e_ok)
        rec("E1 正例·新增条文判 E1 且证据齐即机器签（不再人签）",
            cls_add["tier"] == "E1" and cls_add["disposition"] == "evidence"
            and r_add["decision"] == "SIGNED"
            and r_add["event"]["kind"] == EVIDENCE_KIND,
            r_add.get("reason", ""))

        # 负例：新增条文证据缺第①件（见证双向）即不签、零落账
        led5 = td / "ev-add-miss1.ndjson"
        r_add_no = sign_evidence(before, after_add, pol, led5,
                                 witness_runner=lambda _b, _a, _aff: {
                                     "ok": False, "rows": [], "missing": ["EVI-98"]},
                                 derive_runner=_d_ok, lean_runner=_l_ok, rebases=[],
                                 expected_false_runner=_e_ok)
        rec("E1 负例·新增条文证据缺①（见证双向）即不签且零落账",
            r_add_no["decision"] == "REFUSED" and "①" in r_add_no.get("reason", "")
            and not led5.exists(), r_add_no.get("reason", ""))

        # 方向类仍人签：改公理判 D1(packet)，sign_evidence 不得代签
        after_ax = copy.deepcopy(before)
        ax_id = sorted(after_ax["axioms"])[0]
        after_ax["axioms"][ax_id] = str(after_ax["axioms"][ax_id]) + " "
        cls_ax = classify(before, after_ax, pol)
        led6 = td / "ev-axiom.ndjson"
        r_ax = sign_evidence(before, after_ax, pol, led6)
        rec("方向类不许机器代签·改公理仍判 D1(packet)，evidence 路径拒签",
            cls_ax["tier"] == "D1" and cls_ax["disposition"] == "packet"
            and r_ax["decision"] == "REFUSED" and "非内容类" in r_ax.get("reason", "")
            and not led6.exists(), r_ax.get("reason", ""))

        # 红线二可杀·证据包被改（降级数篡改）→ 摘要重算不符即红
        bad_ev = copy.deepcopy(r_ev["event"])
        bad_ev["evidence"]["items"]["lean_semantic"]["degrade"] = 999
        led_bad = td / "ev-tampered.ndjson"
        led_bad.write_text(_canon(bad_ev) + "\n", encoding="utf-8")
        p_bad, _ = check(led_bad, pol, is_committed=lambda _rel: False)
        rec("红线二可杀·证据包篡改（降级数改 999）即红（摘要在摘要重算）",
            any("证据摘要与重算不符" in x for x in p_bad), "；".join(p_bad[:3]))

        # 红线二可杀·缺件却仍落 evidence_signed（强写 missing）→ 红
        bad_ev2 = copy.deepcopy(r_ev["event"])
        bad_ev2["evidence"]["missing"] = ["lean_semantic"]
        bad_ev2["evidence"]["digest"] = "ed:" + sha16(_canon(bad_ev2["evidence"]["items"]))
        bad_ev2["packet_hash"] = _evidence_hash(
            bad_ev2["policy"], bad_ev2["tier"], bad_ev2["disposition"],
            bad_ev2["basis"], bad_ev2["changes"], bad_ev2["evidence"]["digest"])
        led_bad2 = td / "ev-missing-forced.ndjson"
        led_bad2.write_text(_canon(bad_ev2) + "\n", encoding="utf-8")
        p_bad2, _ = check(led_bad2, pol, is_committed=lambda _rel: False)
        rec("红线二可杀·证据缺件却仍落 evidence_signed 即红（缺一不签）",
            any("证据包缺件却仍落" in x for x in p_bad2), "；".join(p_bad2[:3]))

    # —— 删除走证据签＋第七件潮汐闭合证明（RUL signoff-scope-v2 用户驳回修正一）——
    # 盘上事实全被消费（无天然叶）：内存造一条只存在于 before 的叶条目，再删掉它。
    before_del = copy.deepcopy(before)
    before_del["facts"]["EVI-96"] = {
        "expression": "x_leaf = x_leaf", "axiom_context": [], "derived_from": [],
        "identity": "si:" + "9" * 16, "tier": "alpha_normalized",
        "label": "删除夹具叶条目", "gloss": "只用于删除证据签夹具，无人消费。"}
    after_del = copy.deepcopy(before)
    cls_del = classify(before_del, after_del, pol)
    rec("E2 正例·删条目判 E2（处置 evidence，不人签）",
        cls_del["tier"] == "E2" and cls_del["disposition"] == "evidence",
        f"tier={cls_del['tier']} disposition={cls_del['disposition']}")
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        led = td / "delete.ndjson"
        r_del = sign_evidence(before_del, after_del, pol, led,
                              witness_runner=_w_ok, derive_runner=_d_ok,
                              lean_runner=_l_ok, rebases=[])
        tide = r_del.get("packet", {}).get("evidence", {}).get("items", {}).get(
            "tide_closure", {})
        rec("E2 正例·删除证据包带第七件潮汐闭合证明且闭合（下游点名、无悬空）→ 落账",
            r_del["decision"] == "SIGNED" and tide.get("required") is True
            and tide.get("ok") is True and tide.get("deleted") == ["EVI-96"]
            and not tide.get("dangling")
            and len(led.read_text(encoding="utf-8").splitlines()) == 1,
            r_del.get("reason", ""))
        # 负例：删后仍留悬空引用（材料断言回指被删条目）→ 闭合不过、rollback 零落账
        after_bad = copy.deepcopy(after_del)
        after_bad["claims"] = list(after_bad["claims"]) + [
            {"id": "M-FIXTURE-DANGLE", "text": "删后悬空回指夹具。", "terms": [],
             "disposition": "derived", "derived_to": ["EVI-96"]}]
        led_bad = td / "delete-dangling.ndjson"
        r_bad = sign_evidence(before_del, after_bad, pol, led_bad,
                              witness_runner=_w_ok, derive_runner=_d_ok,
                              lean_runner=_l_ok, rebases=[])
        rec("E2 负例·删后悬空引用（潮汐闭合不过）即不签且零落账（rollback）",
            r_bad["decision"] == "REFUSED" and "⑦" in r_bad.get("reason", "")
            and not led_bad.exists(), r_bad.get("reason", ""))
        # 非删除类不要求第七件：符号变的包 tide_closure.required=False
        rec("E1 正例·非删除类第七件不要求（required=false，不因缺它拒签）",
            r_ev["packet"]["evidence"]["items"]["tide_closure"]["required"] is False,
            str(r_ev["packet"]["evidence"]["items"]["tide_closure"]))

    # —— 证据包第二件三态（工具缺陷修复）：根公式不适用、波及边有反例红、波及边成立 ——
    snap_now = before
    root_res = _evidence_derive(snap_now, ["ONT-08"])
    rec("证据②三态·根公式无上游 → 不适用（ok，可签）并写明「不适用：无上游」",
        root_res["ok"] and not root_res["red"]
        and any(r.get("status") == "not_applicable" and "无上游" in r.get("basis", "")
                for r in root_res["edges"]),
        str(root_res["edges"][:2]))
    holds_res = _evidence_derive(snap_now, ["THM-04"])
    rec("证据②三态·波及边查过无反例 → 成立（ok，可签）",
        holds_res["ok"] and not holds_res["red"]
        and any(r.get("status") == "holds" for r in holds_res["edges"]),
        str(holds_res["edges"][:2]))
    import derive_check as _dc_mod
    from unittest.mock import patch as _patch
    _fake_red = {"edge": "THM-04 ← ONT-08", "verdict": "red",
                 "basis": "夹具：同一模型父真子假",
                 "counterexample": {"seed": "FIXTURE-RED", "edge": "THM-04 ← ONT-08"}}
    with _patch.object(_dc_mod, "check_edge", return_value=_fake_red):
        red_res = _evidence_derive(snap_now, ["THM-04"])
    rec("证据②三态·波及边有反例 → 红（不适用逻辑没放宽）",
        not red_res["ok"] and "THM-04 ← ONT-08" in red_res["red"],
        str(red_res["edges"]))
    with tempfile.TemporaryDirectory() as td2:
        led_red = Path(td2) / "derive-red.ndjson"
        r_red_gate = sign_evidence(before, after_sym, pol, led_red,
                                   witness_runner=_w_ok,
                                   derive_runner=lambda _a, _aff: red_res,
                                   lean_runner=_l_ok, rebases=[])
        rec("证据②三态·波及边有反例 → 拒签且零落账",
            r_red_gate["decision"] == "REFUSED" and "②" in r_red_gate.get("reason", "")
            and not led_red.exists(), r_red_gate.get("reason", ""))
        led_hold = Path(td2) / "derive-hold.ndjson"
        r_hold_gate = sign_evidence(before, after_sym, pol, led_hold,
                                    witness_runner=_w_ok,
                                    derive_runner=lambda _a, _aff: holds_res,
                                    lean_runner=_l_ok, rebases=[])
        rec("证据②三态·波及边成立（无反例） → 可签并落账",
            r_hold_gate["decision"] == "SIGNED"
            and r_hold_gate["event"]["evidence"]["items"]["derive_counterexample"]["ok"]
            and r_hold_gate["event"]["evidence"]["items"]["derive_counterexample"]["scanned_edges"] >= 1,
            r_hold_gate.get("reason", ""))

    # —— 近邻处置事务正负例（RUL probe-layers §三；热包＝新公式文本全抄 GRA-02 语料 →
    #     L5 相似度 1.0 ≥ 阈值，全程临时目录，不碰生产台账）——
    gra02 = before["facts"]["GRA-02"]
    g_texts = sorted(c["text"] for c in before["claims"]
                     if "GRA-02" in c.get("derived_to", []))
    after_hot = copy.deepcopy(before)
    after_hot["facts"]["EVI-99"] = {
        "expression": "x_hot = x_hot", "axiom_context": [], "derived_from": [],
        "identity": "si:" + "c" * 16, "tier": "alpha_normalized",
        "label": gra02["label"], "gloss": gra02["gloss"]}
    after_hot["claims"] = list(before["claims"]) + [
        {"id": "M-FIXTURE-HOT", "text": g_texts[0], "terms": [],
         "disposition": "derived", "derived_to": ["EVI-99"]}]
    cls_hot = classify(before, after_hot, pol)
    packet_hot = build_packet(before, after_hot, cls_hot, pol)
    packet_hot["tier"], packet_hot["disposition"] = "D1", "packet"  # 收签流机械面夹具
    packet_hot["packet_hash"] = _packet_hash(_hashed_body(
        packet_hot["policy"], packet_hot["tier"], packet_hot["disposition"],
        packet_hot["basis"], packet_hot["changes"]))
    packet_hot["content_hash"] = _content_hash(packet_hot)
    ph_hot = packet_hot["packet_hash"]
    hot_map = {}
    for row in packet_hot["neighbors"]["by_fact"]:
        hot_map.update({h["fid"]: h for h in row.get("hot", [])
                        if isinstance(h, dict) and h.get("fid")})
    hot_fids = sorted(hot_map)
    entries_hot = packet_hot["neighbors"]["by_fact"][0]["entries"]
    rank_top = set(_hot_entries(entries_hot, pol["neighbors"]["hot_topk"],
                                pol["neighbors"]["floor_sim"]))
    top1 = max(entries_hot, key=lambda e: float(e["sim"]))["fid"] if entries_hot else ""
    rec("处置事务夹具·热包如仪（EVI-99 全抄 GRA-02 语料 → GRA-02 居首名，定排者前 3 名必入热集）",
        cls_hot["tier"] == "E1" and top1 == "GRA-02" and rank_top <= set(hot_fids),
        f"hot={hot_fids} top3={sorted(rank_top)} top1={top1}")
    hot_all = hot_disps(packet_hot)
    hot_others = [d for d in hot_all if d["fid"] != "GRA-02"]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        store = td / "signoff-packets"
        store.mkdir(parents=True, exist_ok=True)
        (store / "D1-HOT.json").write_text(
            json.dumps(packet_hot, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        led = td / "signoffs.ndjson"
        # 负例一：热点近邻缺处置 → 拒签零落账
        r_no = sign_packet(ph_hot, by="夹具签名人", reason="缺处置", ledger_path=led,
                           policy=pol, packet_dir=store, snap=after_hot)
        rec("处置事务负例·热点近邻缺处置即拒签（逼处置，不是请它看）",
            r_no["decision"] == "REFUSED" and "GRA-02" in r_no.get("reason", "")
            and not led.exists(), r_no.get("reason", ""))
        # 负例二：distinct 缺理由／纯空话 → 拒签
        r_fluff = sign_packet(ph_hot, by="夹具签名人", reason="空话处置", ledger_path=led,
                              policy=pol, packet_dir=store, snap=after_hot,
                              dispositions=[{"fid": "GRA-02", "action": "distinct", "why": "就是不一样"}])
        r_empty = sign_packet(ph_hot, by="夹具签名人", reason="空理由", ledger_path=led,
                              policy=pol, packet_dir=store, snap=after_hot,
                              dispositions=[{"fid": "GRA-02", "action": "distinct", "why": "  "}])
        rec("处置事务负例·distinct 缺理由或纯空话即拒签（地板检查）",
            r_fluff["decision"] == "REFUSED" and r_empty["decision"] == "REFUSED",
            f"{r_fluff.get('reason', '')}｜{r_empty.get('reason', '')}")
        # 负例三：处置引用机器清单之外的条目 → 拒签（自愿只许引用清单，不能自编对象）
        r_unknown = sign_packet(ph_hot, by="夹具签名人", reason="处置越清单", ledger_path=led,
                                policy=pol, packet_dir=store, snap=after_hot,
                                dispositions=[{"fid": "ZZZ-01", "action": "distinct",
                                               "why": "量化论域不同"}])
        rec("处置事务负例·处置引用近邻清单之外条目即拒签（能自愿不能自编）",
            r_unknown["decision"] == "REFUSED" and "清单之外" in r_unknown.get("reason", ""),
            r_unknown.get("reason", ""))
        # 注入防线可杀：抹掉包内热点近邻（榜与热集齐抹）并重算全套哈希（四查过）→ 签名时现算对表仍拒
        inj = copy.deepcopy(packet_hot)
        for row in inj["neighbors"]["by_fact"]:
            row["entries"] = [e for e in row["entries"] if e["fid"] != "GRA-02"]
            row["hot"] = [h for h in row.get("hot", []) if h.get("fid") != "GRA-02"]
            row["nominations"] = [n for n in row.get("nominations", [])
                                  if n.get("fid") != "GRA-02"]
        inj["basis"]["neighbors_digest"] = "nb:" + sha16(_canon(inj["neighbors"]))
        inj["packet_hash"] = _packet_hash(_hashed_body(
            inj["policy"], inj["tier"], inj["disposition"], inj["basis"], inj["changes"]))
        inj["content_hash"] = _content_hash(inj)
        (store / "D1-INJ.json").write_text(
            json.dumps(inj, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        r_inj = sign_packet(inj["packet_hash"], by="夹具签名人", reason="塞假清单", ledger_path=led,
                            policy=pol, packet_dir=store, snap=after_hot)
        rec("注入防线可杀·抹热点近邻（哈希全套重算、包四查过）签名现算对表仍拒",
            r_inj["decision"] == "REFUSED" and "注入防线" in r_inj.get("reason", "")
            and "GRA-02" in r_inj.get("reason", ""), r_inj.get("reason", ""))
        # withdraw：事务中断留痕（signoff_blocked_neighbor），不落 human_signed
        led_w = td / "withdraw.ndjson"
        r_w = sign_packet(ph_hot, by="夹具签名人", reason="先撤草稿", ledger_path=led_w,
                          policy=pol, packet_dir=store, snap=after_hot,
                          dispositions=[{"fid": "GRA-02", "action": "withdraw", "why": ""}]
                          + hot_others)
        rec("处置事务·withdraw 中断落 signoff_blocked_neighbor（提示先撤草稿）",
            r_w["decision"] == "BLOCKED"
            and r_w["event"]["kind"] == "signoff_blocked_neighbor"
            and {"fid": "GRA-02", "action": "withdraw", "why": ""} in r_w["event"]["neighbors"]
            and "先撤草稿" in r_w.get("reason", ""),
            r_w.get("reason", ""))
        p_w, _st_w = check(led_w, pol, store, is_committed=lambda _rel: True)
        rec("withdraw 后果·包未决且非本批新建仍红（blocked 不豁免红线四）",
            any("无签/驳事件" in x and "D1-HOT" in x for x in p_w), "；".join(p_w[:3]))
        # escalate：包转待人裁（neighbor_escalated）——红线四豁免、不红（独立包仓防杂音）
        store_e = td / "store-escalate"
        store_e.mkdir()
        (store_e / "D1-HOT.json").write_text(
            json.dumps(packet_hot, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        led_e0 = td / "escalate0.ndjson"
        p_e0, _st_e0 = check(led_e0, pol, store_e, is_committed=lambda _rel: True)
        led_e = td / "escalate.ndjson"
        r_e = sign_packet(ph_hot, by="夹具签名人", reason="判不了交人裁", ledger_path=led_e,
                          policy=pol, packet_dir=store_e, snap=after_hot,
                          dispositions=[{"fid": "GRA-02", "action": "escalate", "why": ""}]
                          + hot_others)
        p_e, st_e = check(led_e, pol, store_e, is_committed=lambda _rel: True)
        rec("处置事务·escalate 落 neighbor_escalated、包转待人裁不红（stats 报数）",
            r_e["decision"] == "ESCALATED"
            and r_e["event"]["kind"] == "neighbor_escalated"
            and any("无签/驳事件" in x and "D1-HOT" in x for x in p_e0)
            and not p_e and st_e.get("neighbor_escalated") == 1,
            f"未决红先现={any('D1-HOT' in x for x in p_e0)}；签后={'；'.join(p_e[:2])}")
        # 正例：distinct 带实理由 → human_signed，处置全文进事件
        why = "量化论域不同：EVI-99 立的是执行者子集闭包，非 GRA-02 的血缘账本溯源"
        r_ok = sign_packet(ph_hot, by="夹具签名人", reason="处置齐再签", ledger_path=led,
                           policy=pol, packet_dir=store, snap=after_hot,
                           dispositions=[{"fid": "GRA-02", "action": "distinct", "why": why}]
                           + hot_others)
        rec("处置事务正例·distinct 全文进 human_signed（一层不漏）",
            r_ok["decision"] == "SIGNED"
            and {"fid": "GRA-02", "action": "distinct", "why": why} in r_ok["event"]["neighbors"]
            and set(r_ok["event"]) == HUMAN_EVENT_NEIGHBOR_KEYS,
            r_ok.get("reason", ""))
        face_hot = _neighbors_face_from(after_hot, exclude=frozenset({"EVI-99"}))
        p_ok, _st_ok = check(led, pol, store, is_committed=lambda _rel: False,
                             audit_face=face_hot, audit_snap=after_hot)
        rec("红线六正例·处置齐、理由实、无判重 → 审计回放零红",
            not p_ok, "；".join(p_ok[:3]))
        # —— 自愿处置（RUL probe-trigger-relative）：热集外、机器清单内 → 签后另落一行 ——
        listed = _listed_entries(packet_hot["neighbors"])
        cold = sorted(f for f in listed if f not in hot_map)
        rec("自愿处置夹具·清单内确有热集外条目可自愿", bool(cold), f"cold={cold[:3]}")
        if cold:
            led_v = td / "voluntary.ndjson"
            vwhy = "量化论域不同：自愿顺手记第 4 名以下，不是本条断言"
            r_v = sign_packet(ph_hot, by="夹具签名人", reason="热集齐＋一条自愿",
                              ledger_path=led_v, policy=pol, packet_dir=store, snap=after_hot,
                              dispositions=hot_all + [{"fid": cold[0], "action": "distinct",
                                                       "why": vwhy}])
            lines_v = led_v.read_text(encoding="utf-8").splitlines()
            ev_h, ev_v = json.loads(lines_v[0]), json.loads(lines_v[1])
            rec("自愿处置正例·热集进 human_signed、自愿另落 neighbor_disposition（一账两行）",
                r_v["decision"] == "SIGNED" and len(lines_v) == 2
                and ev_h["kind"] == "human_signed" and ev_v["kind"] == VOLUNTARY_KIND
                and [d["fid"] for d in ev_v["neighbors"]] == [cold[0]]
                and cold[0] not in [d["fid"] for d in ev_h.get("neighbors", [])]
                and ev_v["prev"] == ph_hot,
                f"{ev_h['kind']}／{ev_v['kind']}／自愿 {[d['fid'] for d in ev_v['neighbors']]}")
            p_v, _st_v = check(led_v, pol, store, is_committed=lambda _rel: False,
                               audit_face=face_hot, audit_snap=after_hot)
            rec("自愿处置正例·六红线零（自愿回放查清单与理由地板）",
                not p_v, "；".join(p_v[:3]))
            led_v2 = td / "voluntary-badaction.ndjson"
            r_vw = sign_packet(ph_hot, by="夹具签名人", reason="自愿用 withdraw",
                               ledger_path=led_v2, policy=pol, packet_dir=store,
                               snap=after_hot,
                               dispositions=hot_all + [{"fid": cold[0], "action": "withdraw",
                                                        "why": ""}])
            rec("自愿处置负例·自愿只收 distinct（withdraw 拒且零落账）",
                r_vw["decision"] == "REFUSED" and not led_v2.exists(), r_vw.get("reason", ""))
            bad_ev = dict(ev_v)
            bad_ev["neighbors"] = [{"fid": "ZZZ-09", "action": "distinct",
                                    "why": "量化论域不同"}]
            led_vb = td / "voluntary-forged.ndjson"
            led_vb.write_text(lines_v[0] + "\n" + _canon(bad_ev) + "\n", encoding="utf-8")
            p_vb, _ = check(led_vb, pol, store, is_committed=lambda _rel: False,
                            audit_face=face_hot, audit_snap=after_hot)
            rec("红线六可杀·自愿处置引用清单外条目即红（自编对象）",
                any("自编对象" in x for x in p_vb), "；".join(p_vb[:3]))
        # 红线六可杀·型一：已签事件抹掉处置（sim 仍超阈而无处置）→ 红
        ev_stripped = {k: v for k, v in r_ok["event"].items() if k != "neighbors"}
        led_a1 = td / "audit1.ndjson"
        led_a1.write_text(_canon(ev_stripped) + "\n", encoding="utf-8")
        p_a1, _ = check(led_a1, pol, store, is_committed=lambda _rel: False,
                        audit_face=face_hot, audit_snap=after_hot)
        rec("红线六可杀·型一 sim 仍超阈而无处置即红",
            any("无处置" in x for x in p_a1), "；".join(p_a1[:3]))
        # 红线六可杀·型二：处置理由纯空话 → 红
        ev_fluff = {**r_ok["event"],
                    "neighbors": [{"fid": "GRA-02", "action": "distinct", "why": "好的"}]}
        led_a2 = td / "audit2.ndjson"
        led_a2.write_text(_canon(ev_fluff) + "\n", encoding="utf-8")
        p_a2, _ = check(led_a2, pol, store, is_committed=lambda _rel: False,
                        audit_face=face_hot, audit_snap=after_hot)
        rec("红线六可杀·型二 处置理由纯空话即红",
            any("纯空话" in x for x in p_a2), "；".join(p_a2[:3]))
        # 红线六可杀·型三：distinct 而今 L1 现判重（后来真重了）→ 红
        after_dup = copy.deepcopy(after_hot)
        after_dup["facts"]["EVI-100"] = dict(after_hot["facts"]["EVI-99"],
                                             identity="si:" + "d" * 16,
                                             label="判重替身", gloss="与 EVI-99 同式判重替身。")
        face_dup = _neighbors_face_from(after_dup, exclude=frozenset({"EVI-99"}))
        p_a3, _ = check(led, pol, store, is_committed=lambda _rel: False,
                        audit_face=face_dup, audit_snap=after_dup)
        rec("红线六可杀·型三 distinct 而今 L1/L2 现判重即红（后来真重了）",
            any("现判重" in x and "EVI-100" in x for x in p_a3), "；".join(p_a3[:3]))
        # 红线六可杀·换装面：包内铭牌换哈希（重算全套哈希过四查）→ 审计红
        swap = copy.deepcopy(packet_hot)
        swap["neighbors"] = {**swap["neighbors"], "sim": "sim:ffffffffffffffff"}
        swap["basis"]["neighbors_digest"] = "nb:" + sha16(_canon(swap["neighbors"]))
        swap["packet_hash"] = _packet_hash(_hashed_body(
            swap["policy"], swap["tier"], swap["disposition"], swap["basis"], swap["changes"]))
        swap["content_hash"] = _content_hash(swap)
        (store / "D1-SWAP.json").write_text(
            json.dumps(swap, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        led_swap = td / "swap.ndjson"
        r_swap = sign_packet(swap["packet_hash"], by="夹具签名人", reason="换装负例",
                             ledger_path=led_swap, policy=pol, packet_dir=store,
                             snap=after_hot,
                             dispositions=[{"fid": "GRA-02", "action": "distinct", "why": why}]
                             + hot_others)
        p_swap, _ = check(led_swap, pol, store, is_committed=lambda _rel: False,
                          audit_face=face_hot, audit_snap=after_hot)
        rec("红线六可杀·相似度器铭牌换哈希未复审即红（换装自动对表）",
            r_swap["decision"] == "SIGNED"
            and any("铭牌" in x for x in p_swap), "；".join(p_swap[:3]))
        # —— K1 身份漂移归因（RUL drift-attribution）：旧签包冻的是签发时点身份；
        #    现语料不符先在已签包的身份变迁链里找路——找到＝不红＋落 drift_attributed，
        #    找不到＝红点名缺链；未签包不算来源，本批自身的包可作来源（防死锁）。——
        k1_fid, k1_nb = "EVI-99", "GRA-02"
        k1_a = "si:" + "a" * 16       # 更早的旧包记 A→B 的 A
        k1_b = "si:" + "b" * 16       # 旧包签发时点身份（B）
        k1_c = "si:" + "c" * 16       # 现语料身份（C）
        snap_k1 = copy.deepcopy(after_hot)
        snap_k1["facts"][k1_fid]["gloss"] = "身份漂移归因夹具：现语料已改写后的新人话。"
        snap_k1["facts"][k1_fid]["identity"] = k1_c
        face_k1 = _neighbors_face_from(snap_k1, exclude=frozenset({k1_fid}))
        drift_doc = copy.deepcopy(packet_hot)
        for row in drift_doc["neighbors"]["by_fact"]:
            for e in row.get("entries", []):
                if e.get("fid") == k1_nb:
                    e["sim"] = 0.5      # 强制一条「包内冻结相似度 ≠ 现算」
        # 旧包的身份对比表记 A→B（签发时点值 B；现语料 C）
        drift_doc["identity_table"] = list(drift_doc.get("identity_table") or []) + [
            [k1_fid, k1_a, k1_b]]
        ident_k1 = _packet_identity_map(drift_doc)
        q_doc = {"packet_hash": "ph:" + "1" * 16,
                 "identity_table": [[k1_fid, k1_a, k1_b]]}   # 已签包 Q：A→B
        r_doc = {"packet_hash": "ph:" + "2" * 16,
                 "identity_table": [[k1_fid, k1_b, k1_c]]}   # 已签包 R：B→C
        signed_k1 = drift_edges_from([("K1-Q", q_doc), ("K1-R", r_doc)])
        k1_hot_event = r_ok["event"]   # 本批旧包的 human_signed 事件（后段代签块会重名 r_ok）
        attr_k1: list = []
        probs_k1 = audit_neighbors(k1_hot_event, drift_doc, pol, face=face_k1,
                                   snap=snap_k1, identity_map=ident_k1,
                                   drift_edges=signed_k1, attributions=attr_k1,
                                   audited_tag="K1-旧包")
        rec("K1 正例·可归因：旧包记 A→B、已签包记 B→C、现语料 C → 不红且记归因",
            not any("重算漂移" in x or "确定提名者漂移" in x for x in probs_k1)
            and any(a["fact_id"] == k1_fid and a["from"] == k1_b
                    and a["to"] == k1_c and a["chain"] for a in attr_k1),
            f"红={probs_k1[:2]}；归因="
            f"{[(a['fact_id'], a['from'], a['to']) for a in attr_k1][:1]}")
        attr_k1n: list = []
        probs_k1n = audit_neighbors(k1_hot_event, drift_doc, pol, face=face_k1,
                                    snap=snap_k1, identity_map=ident_k1,
                                    drift_edges=drift_edges_from([]),
                                    attributions=attr_k1n, audited_tag="K1-旧包")
        rec("K1 负例·不可归因：无已签包解释 B→C → 红并点名公式／旧值／新值／缺链",
            any("归因失败" in x and "缺链" in x and k1_fid in x
                and k1_b in x and k1_c in x for x in probs_k1n) and not attr_k1n,
            "；".join(probs_k1n[:2]))
        unsigned_sources = signed_drift_docs([], {"ph:" + "2" * 16: ("K1-R", r_doc)})
        rec("K1 规则五·未签的包即使记 B→C 也不算归因（来源只认已签）",
            unsigned_sources == [] and drift_edges_from(unsigned_sources) == {},
            f"sources={unsigned_sources}")
        attr_self: list = []
        probs_self = audit_neighbors(
            k1_hot_event, drift_doc, pol, face=face_k1, snap=snap_k1,
            identity_map=ident_k1,
            drift_edges=drift_edges_from([], include_docs=[("K1-R", r_doc)]),
            attributions=attr_self, audited_tag="K1-本批")
        rec("K1 规则六·本批自身的包可作归因来源（防死锁）",
            not any("重算漂移" in x for x in probs_self) and bool(attr_self),
            f"红={probs_self[:1]}；归因={len(attr_self)}")
        led_k1 = td / "k1-drift.ndjson"
        led_k1.write_text(_canon(k1_hot_event) + "\n", encoding="utf-8")
        n_k1 = record_drift_events(led_k1, attr_k1, pol)
        n_k1b = record_drift_events(led_k1, attr_k1, pol)
        ev_k1 = json.loads(led_k1.read_text(encoding="utf-8").splitlines()[-1])
        rec("K1 过程事件·归因成功落 drift_attributed（包／公式／身份写明；重跑幂等）",
            n_k1 == 1 and n_k1b == 0 and ev_k1["kind"] == DRIFT_KIND
            and set(ev_k1) == set(DRIFT_EVENT_KEYS)
            and ev_k1["drift"]["fact_id"] == k1_fid
            and "K1-R" in ev_k1["reason"] and k1_b in ev_k1["reason"]
            and k1_c in ev_k1["reason"],
            f"n={n_k1}/{n_k1b}；reason={ev_k1.get('reason', '')[:100]}")
        p_k1, st_k1 = check(led_k1, pol, store, is_committed=lambda _rel: False,
                            audit_face=face_k1, audit_snap=snap_k1)
        rec("K1 台账自洽·drift_attributed 过红线（过程事件不破 prev 链／不重复）",
            not any(DRIFT_KIND in x or "归因体不合形" in x for x in p_k1)
            and st_k1.get("drift_attributed") == 1,
            "；".join(p_k1[:3]))
        # 生产落账路径：check 发现可归因漂移 → 自动追加 drift_attributed；再跑不重复
        # （本批自身的包经 drift_include 入图——RUL drift-attribution §六防死锁正路）
        drift_doc["basis"]["identities_digest"] = "idx:" + sha16(
            _canon(drift_doc["identity_table"]))
        drift_doc["basis"]["neighbors_digest"] = "nb:" + sha16(
            _canon(drift_doc["neighbors"]))
        drift_doc["packet_hash"] = _packet_hash(_hashed_body(
            drift_doc["policy"], drift_doc["tier"], drift_doc["disposition"],
            drift_doc["basis"], drift_doc["changes"]))
        drift_doc["content_hash"] = _content_hash(drift_doc)
        store_k1 = td / "k1-store"
        store_k1.mkdir()
        (store_k1 / "K1-OLD.json").write_text(
            json.dumps(drift_doc, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        ev_old = {"kind": "human_signed", "policy": drift_doc["policy"],
                  "packet_hash": drift_doc["packet_hash"], "signer": "夹具签名人",
                  "reason": "K1 旧包（签发时点身份 B）", "prev": GENESIS,
                  "neighbors": r_ok["event"]["neighbors"]}
        led_k1_auto = td / "k1-drift-auto.ndjson"
        led_k1_auto.write_text(_canon(ev_old) + "\n", encoding="utf-8")
        _p_a1, st_a1 = check(led_k1_auto, pol, store_k1,
                             is_committed=lambda _rel: False,
                             audit_face=face_k1, audit_snap=snap_k1,
                             record_attribution=True,
                             drift_include=[("K1-R", r_doc)])
        _p_a2, st_a2 = check(led_k1_auto, pol, store_k1,
                             is_committed=lambda _rel: False,
                             audit_face=face_k1, audit_snap=snap_k1,
                             record_attribution=True,
                             drift_include=[("K1-R", r_doc)])
        rec("K1 落账路径·check 自动追加 drift_attributed（二次跑不重复）",
            st_a1.get("drift_attributed") == 1 and st_a2.get("drift_attributed") == 1
            and len(led_k1_auto.read_text(encoding="utf-8").splitlines()) == 2,
            f"一次={st_a1.get('drift_attributed')} 二次={st_a2.get('drift_attributed')}"
            f"；红={'；'.join(_p_a1[:2])}")
        # —— I2b 归因补漏（RUL drift-attribution 落地缺口）：D1 身份表只收存活条目，
        #    本包动血条目自身不在表里——它改写后与邻居的 sim 漂移原先连候选都没有，
        #    只能红成「语料文本已被改」。从 change_detail 的 after 补入即可归因。——
        i2_own = {"packet_hash": "ph:" + "3" * 16,
                  "tier": "D1", "disposition": "packet",
                  "changes": [{"fact_id": k1_fid, "kinds": ["added"]}],
                  "change_detail": [{"fact_id": k1_fid, "kinds": ["added"],
                                     "detail": {"added": [None, k1_b]}}],
                  "identity_table": []}
        i2_map = _packet_identity_map(i2_own)
        i2_cands = _drift_candidates(
            [k1_fid], {"facts": {k1_fid: {"identity": k1_c}}}, i2_map,
            drift_edges_from([], include_docs=[("K1-R", r_doc)]))
        rec("I2b 归因补漏·本包动血条目自身身份从 change_detail 入图 → 自身代码改写的近邻漂移可归因",
            i2_map.get(k1_fid) == k1_b and len(i2_cands) == 1
            and i2_cands[0]["chain"] is not None,
            f"map={i2_map.get(k1_fid)}；候选="
            f"{[(c['fact_id'], c['from'], c['to'], bool(c['chain'])) for c in i2_cands]}")

    # —— 撤单正负例（signoff_retracted，误事件闭集修正；全程临时目录，不碰生产台账）。
    # 底本＝意图册二批自误自愿处置（提交 59094a1）：签包多带一条不在包内清单的自愿处置
    # ——签侧放行（机器清单＝包内∪现算：建包面抽走 AUD-06 模拟「兄弟未落地」，签面
    # 全量含 AUD-06 → 现算清单点名它）、审计只认包内清单 → 红线六红；当时只能提交前
    # 手工删行（灰区），正路＝追加撤单行：被撤行不再计红线、行仍在可追查。
    before_minus = copy.deepcopy(before)
    del before_minus["facts"]["AUD-06"]
    after_minus = copy.deepcopy(after_hot)
    after_minus["facts"].pop("AUD-06")
    after_minus["claims"] = [c for c in after_hot["claims"]
                             if "AUD-06" not in c.get("derived_to", [])]
    cls_asym = classify(before_minus, after_minus, pol)
    packet_asym = build_packet(before_minus, after_minus, cls_asym, pol)
    packet_asym["tier"], packet_asym["disposition"] = "D1", "packet"  # 收签流机械面夹具
    packet_asym["packet_hash"] = _packet_hash(_hashed_body(
        packet_asym["policy"], packet_asym["tier"], packet_asym["disposition"],
        packet_asym["basis"], packet_asym["changes"]))
    packet_asym["content_hash"] = _content_hash(packet_asym)
    ph_asym = packet_asym["packet_hash"]
    why_asym = "量化论域不同：AUD-06 审计域断言，非本夹具断言"
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        store = td / "signoff-packets"
        store.mkdir(parents=True, exist_ok=True)
        (store / "D1-ASYM.json").write_text(
            json.dumps(packet_asym, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        led_a = td / "asym.ndjson"
        r_a = sign_packet(ph_asym, by="夹具签名人", reason="不对称复演", ledger_path=led_a,
                          policy=pol, packet_dir=store, snap=after_hot,
                          dispositions=hot_disps(packet_asym)
                          + [{"fid": "AUD-06", "action": "distinct", "why": why_asym}])
        p_a, _st_a = check(led_a, pol, store, is_committed=lambda _rel: False,
                           audit_face=face_hot, audit_snap=after_hot)
        rec("验单不对称复演·签侧放行包外自愿（包内∪现算）而审计只认包内清单即红",
            r_a["decision"] == "SIGNED"
            and "AUD-06" in r_a.get("voluntary_off_record", [])
            and any("AUD-06" in x and "不在机器近邻清单" in x for x in p_a),
            f"sign={r_a['decision']}；red={'；'.join(x for x in p_a if 'AUD-06' in x)[:100]}")
        # 正路：撤该自愿行（追加 tombstone，不删行）→ 六红线零
        lines_a = led_a.read_text(encoding="utf-8").splitlines()
        ev_vol_a = json.loads(lines_a[1])
        r_ret = retract_event(event_digest(ev_vol_a), by="夹具签发人",
                              reason="撤自误：包外自愿一条（59094a1 同型事故正路化）",
                              ledger_path=led_a, policy=pol)
        p_a2, st_a2 = check(led_a, pol, store, is_committed=lambda _rel: False,
                            audit_face=face_hot, audit_snap=after_hot)
        rec("撤单正例·追加 signoff_retracted 后被撤行不再计红线（不删行、prev 链不断）",
            r_ret["decision"] == "RETRACTED"
            and r_ret["event"]["kind"] == RETRACT_KIND
            and r_ret["event"]["target"] == {"digest": event_digest(ev_vol_a),
                                             "kind": VOLUNTARY_KIND}
            and len(led_a.read_text(encoding="utf-8").splitlines()) == 3
            and not p_a2
            and st_a2.get("signoff_retracted") == 1
            and st_a2.get("retracted_lines") == 1,
            f"{'；'.join(p_a2[:2])}；retracted={st_a2.get('retracted_lines')}")
        # 负例：重复撤同一行 → 拒撤零落账；强写重复撤单 → 红
        r_dup = retract_event(event_digest(ev_vol_a), by="夹具签发人", reason="再撤一次",
                              ledger_path=led_a, policy=pol)
        led_dup = td / "dup-retract.ndjson"
        led_dup.write_text(led_a.read_text(encoding="utf-8")
                           + _canon({**r_ret["event"],
                                     "prev": r_ret["event"]["packet_hash"]}) + "\n",
                           encoding="utf-8")
        p_dup, _ = check(led_dup, pol, store, is_committed=lambda _rel: False,
                         audit_face=face_hot, audit_snap=after_hot)
        rec("撤单可杀·重复撤同一行即红（且拒撤零落账）",
            r_dup["decision"] == "REFUSED"
            and len(led_a.read_text(encoding="utf-8").splitlines()) == 3
            and any("重复撤同一行" in x for x in p_dup),
            f"{r_dup.get('reason', '')}｜{'；'.join(p_dup[:2])}")
        # 负例：引用不存在的行 → 拒撤零落账；强写 → 红
        ghost_digest = "ev:" + "0" * 16
        r_ghost = retract_event(ghost_digest, by="夹具签发人", reason="指空撤单",
                                ledger_path=led_a, policy=pol)
        led_ghost = td / "ghost-retract.ndjson"
        led_ghost.write_text(_canon({"kind": RETRACT_KIND,
                                     "policy": {"id": pol["policy"]["id"],
                                                "version": pol["_version"]},
                                     "packet_hash": "ph:" + "0" * 16,
                                     "target": {"digest": ghost_digest,
                                                "kind": "human_signed"},
                                     "signer": "伪造", "reason": "指空撤单",
                                     "prev": GENESIS}) + "\n", encoding="utf-8")
        p_ghost, _ = check(led_ghost, pol, store, is_committed=lambda _rel: False)
        rec("撤单可杀·引用不存在的行必红（行指纹对不上更早各行；拒撤零落账）",
            r_ghost["decision"] == "REFUSED"
            and any("引用不存在的行" in x for x in p_ghost),
            f"{r_ghost.get('reason', '')}｜{'；'.join(p_ghost[:2])}")
        # 负例：撤单撤撤单 → 拒撤零落账；强写 → 红（翻案走裁定）
        r_rr = retract_event(event_digest(r_ret["event"]), by="夹具签发人",
                             reason="撤撤单", ledger_path=led_a, policy=pol)
        led_rr = td / "retract-retract.ndjson"
        led_rr.write_text(led_a.read_text(encoding="utf-8")
                          + _canon({"kind": RETRACT_KIND,
                                    "policy": {"id": pol["policy"]["id"],
                                               "version": pol["_version"]},
                                    "packet_hash": r_ret["event"]["packet_hash"],
                                    "target": {"digest": event_digest(r_ret["event"]),
                                               "kind": RETRACT_KIND},
                                    "signer": "伪造", "reason": "撤撤单",
                                    "prev": r_ret["event"]["packet_hash"]}) + "\n",
                          encoding="utf-8")
        p_rr, _ = check(led_rr, pol, store, is_committed=lambda _rel: False,
                        audit_face=face_hot, audit_snap=after_hot)
        rec("撤单可杀·撤单不可撤即红（翻案走裁定；拒撤零落账）",
            r_rr["decision"] == "REFUSED"
            and any("撤单不可撤" in x for x in p_rr),
            f"{r_rr.get('reason', '')}｜{'；'.join(p_rr[:2])}")
        # 负例：撤单 schema 不合（缺 target）→ 红且不生效
        led_br = td / "bad-retract.ndjson"
        led_br.write_text(_canon({"kind": RETRACT_KIND,
                                  "policy": {"id": pol["policy"]["id"],
                                             "version": pol["_version"]},
                                  "packet_hash": ph_asym, "signer": "伪造",
                                  "reason": "缺 target", "prev": GENESIS}) + "\n",
                          encoding="utf-8")
        p_br, _ = check(led_br, pol, store, is_committed=lambda _rel: False)
        rec("撤单可杀·事件体不合 schema 即红且不生效（缺 target）",
            any("事件体不合 schema" in x for x in p_br), "；".join(p_br[:2]))
        # 后果面：撤已决裁决 → 包回到未决（红线四复红）；撤后重签合法（一包一决不算双签）
        r_ret2 = retract_event(event_digest(json.loads(lines_a[0])), by="夹具签发人",
                               reason="误签撤回（红线四复红验单）", ledger_path=led_a,
                               policy=pol)
        p_a3, _ = check(led_a, pol, store, is_committed=lambda _rel: True,
                        audit_face=face_hot, audit_snap=after_hot)
        rec("撤单后果·被撤裁决不再算包已决（红线四复红）",
            r_ret2["decision"] == "RETRACTED"
            and any("无签/驳事件" in x and "D1-ASYM" in x for x in p_a3),
            "；".join(p_a3[:2]))
        r_resign = sign_packet(ph_asym, by="夹具签名人", reason="撤后重签", ledger_path=led_a,
                               policy=pol, packet_dir=store, snap=after_hot,
                               dispositions=hot_disps(packet_asym))
        p_a4, _ = check(led_a, pol, store, is_committed=lambda _rel: False,
                        audit_face=face_hot, audit_snap=after_hot)
        rec("撤单正例·撤后重签过一包一决（被撤双签不红）",
            r_resign["decision"] == "SIGNED" and not p_a4,
            f"{r_resign.get('reason', '')}｜{'；'.join(p_a4[:2])}")

    # —— 眼睛插座正负例（RUL eye-socket；全程临时目录与内存夹具，不碰生产台账）——
    import eyes as eyes_mod
    import probe
    from eyes.llm import LlmJudge as _LlmJudge

    try:
        epol = eyes_mod.load_policy()
        rec("眼睛政策在场且自洽（定排者恰一只且确定、热集 k 与地板线同数双对表、修订链口径）",
            epol["policy"]["ranker"] == "eye-ngram"
            and epol["_version"].startswith("ep:")
            and epol["policy"]["hot_k"] == pol["neighbors"]["hot_topk"]
            and epol["policy"]["floor_sim"] == pol["neighbors"]["floor_sim"],
            epol["_version"])
    except eyes_mod.EyeError as e:
        rec("眼睛政策在场且自洽（定排者恰一只且确定、热集 k 与地板线同数双对表、修订链口径）",
            False, str(e))
    frozen = eyes_mod.run_frozen_set()
    rec("冻结考题组全绿（定排者每批全跑 diff 零＋期望榜；anchored 眼按录音——缺席时读夹具证）",
        all(ok for _cid, ok, _d in frozen) and len(frozen) >= 5,
        "；".join(f"{cid}:{d}" for cid, ok, d in frozen if not ok)[:160])

    # 验收硬标准一（AGT-13 逼出 EVI-03 进必处置清单）：内存造 AGT-13 新增 → D1 包热集必含 EVI-03（via 提名者），
    # 且 EVI-03 不在定排者前 k（追加提名真起作用）；eye-llm-judge 缺席如实记。
    after_agt13 = copy.deepcopy(before)
    after_agt13["facts"]["AGT-91"] = {
        "expression": "record(ctx(a, t)) → cited(ctx(a, t))", "axiom_context": [],
        "derived_from": [], "identity": "si:" + "1" * 16, "tier": "alpha_normalized",
        "label": "上下文只记引用",
        "gloss": "上下文箱里的大块内容换成可解指针与短预览，全文原文放物件库。"}
    cls_agt13 = classify(before, after_agt13, pol)
    packet_agt13 = build_packet(before, after_agt13, cls_agt13, pol)
    packet_agt13["tier"], packet_agt13["disposition"] = "D1", "packet"  # 收签流机械面夹具
    packet_agt13["packet_hash"] = _packet_hash(_hashed_body(
        packet_agt13["policy"], packet_agt13["tier"], packet_agt13["disposition"],
        packet_agt13["basis"], packet_agt13["changes"]))
    packet_agt13["content_hash"] = _content_hash(packet_agt13)
    row13 = next(r for r in packet_agt13["neighbors"]["by_fact"] if r["fact_id"] == "AGT-91")
    hot13 = {h["fid"]: h for h in row13["hot"]}
    rec("验收硬标准一·AGT-13 逼出 EVI-03 进必处置清单（提名者在 n-gram 榜单外追加提名真起作用）",
        cls_agt13["tier"] == "E1" and "EVI-03" in hot13
        and "eye-scripted-judge" in hot13["EVI-03"]["via"]
        and not any(e["fid"] == "EVI-03" for e in row13["entries"]),
        f"hot={sorted(hot13)}")
    eyes13 = {e["id"]: e for e in packet_agt13["neighbors"]["eyes"]}
    epol13 = eyes_mod.load_policy()
    roster13 = {epol13["policy"]["ranker"], *epol13["policy"]["nominators"]}
    absent13 = [e for e in eyes13.values() if e.get("status") == "absent"]
    rec("验收硬标准一·眼睛清单与缺席如实（名册对政策；缺席记 absent＋闭集理由；铭牌哈希齐）",
            set(eyes13) == roster13
            and all(e["plate"].startswith("np:") for e in eyes13.values())
            and all(e.get("status") in ("present", "absent", "rejected")
                    for e in eyes13.values())
            and all(str(e.get("reason", "")).split("：")[0] in eyes_mod.ABSENT_REASONS
                    for e in absent13),
            eyes13["eye-llm-judge"].get("reason", "present"))
    # 验收硬标准二（AGT-14 sanity）：定排者榜首仍 CTX-10（行为不变——冻结组 FS-2 另证，包面再证一手）
    after_agt14 = copy.deepcopy(before)
    after_agt14["facts"]["AGT-92"] = {
        "expression": "cost(ctx(a, t)) = spent(a, t)", "axiom_context": [],
        "derived_from": [], "identity": "si:" + "2" * 16, "tier": "alpha_normalized",
        "label": "花费按上下文复算", "gloss": "代理每轮花费可按上下文复算，不靠自报。"}
    packet_agt14 = build_packet(before, after_agt14, classify(before, after_agt14, pol), pol)
    row14 = next(r for r in packet_agt14["neighbors"]["by_fact"] if r["fact_id"] == "AGT-92")
    rec("验收硬标准二·AGT-14 仍被定排者榜首命中（CTX-10，n-gram 行为不变）",
        row14["entries"] and row14["entries"][0]["fid"] == "CTX-10",
        f"榜首 {row14['entries'][0]['fid'] if row14['entries'] else '∅'}")

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        store = td / "signoff-packets"
        store.mkdir(parents=True, exist_ok=True)
        (store / "D1-AGT13.json").write_text(
            json.dumps(packet_agt13, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        led = td / "signoffs.ndjson"
        why13 = "量化论域不同：AGT-91 立的是上下文域引用化，EVI-03 是证据状态域——同构跨域非同一断言"
        r13 = sign_packet(packet_agt13["packet_hash"], by="夹具签名人", reason="AGT-13 收签",
                          ledger_path=led, policy=pol, packet_dir=store, snap=after_agt13,
                          dispositions=hot_disps(packet_agt13, why=why13))
        rec("验收硬标准一·签名面逼出 EVI-03 处置（缺它即拒签：只给定排者前 k 处置时必拒）",
            r13["decision"] == "SIGNED"
            and any(d["fid"] == "EVI-03" for d in r13["event"].get("neighbors", [])),
            r13.get("reason", ""))
        r13_no = sign_packet(packet_agt13["packet_hash"], by="夹具签名人",
                             reason="漏掉 EVI-03 处置", ledger_path=td / "no.ndjson",
                             policy=pol, packet_dir=store, snap=after_agt13,
                             dispositions=[d for d in hot_disps(packet_agt13, why=why13)
                                           if d["fid"] != "EVI-03"])
        rec("验收硬标准一·缺 EVI-03 处置即拒签（追加提名把 EVI-03 钉进必处置清单）",
            r13_no["decision"] == "REFUSED" and "EVI-03" in r13_no.get("reason", ""),
            r13_no.get("reason", ""))
        face13 = _neighbors_face_from(after_agt13, exclude=frozenset({"AGT-91"}))
        p13, _st13 = check(led, pol, store, is_committed=lambda _rel: False,
                           audit_face=face13, audit_snap=after_agt13)
        rec("红线六正例·眼睛面包审计回放零红（清单齐、确定眼对表、anchored 缺席如实）",
            not p13, "；".join(p13[:3]))

    # 红线六可杀·N3（抹掉在役提名者）与缺眼睛清单：伪造包过四查、签名面被注入防线顶回，
    # 强写人签事件（照包内热集给足处置）→ 审计回放照红——缺席必须如实记，不许静默抹掉。
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        store = td / "signoff-packets"
        store.mkdir(parents=True, exist_ok=True)
        face13 = _neighbors_face_from(after_agt13, exclude=frozenset({"AGT-91"}))
        why13 = "量化论域不同：AGT-91 立的是上下文域引用化，EVI-03 是证据状态域——同构跨域非同一断言"

        def _rehash(pk: dict) -> dict:
            pk["basis"]["neighbors_digest"] = "nb:" + sha16(_canon(pk["neighbors"]))
            pk["packet_hash"] = _packet_hash(_hashed_body(
                pk["policy"], pk["tier"], pk["disposition"], pk["basis"], pk["changes"]))
            pk["content_hash"] = _content_hash(pk)
            return pk

        ghost = copy.deepcopy(packet_agt13)
        ghost["neighbors"] = {**ghost["neighbors"],
                              "eyes": [e for e in ghost["neighbors"]["eyes"]
                                       if e["id"] != "eye-scripted-judge"]}
        for row in ghost["neighbors"]["by_fact"]:
            row["nominations"] = []
            row["hot"] = [h for h in row["hot"]
                          if "eye-scripted-judge" not in h.get("via", [])]
        _rehash(ghost)
        (store / "D1-GHOST-EYE.json").write_text(
            json.dumps(ghost, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        r_g = sign_packet(ghost["packet_hash"], by="夹具签名人", reason="抹眼负例",
                          ledger_path=td / "g.ndjson", policy=pol, packet_dir=store,
                          snap=after_agt13, dispositions=hot_disps(ghost, why=why13))
        led_g = td / "ghost.ndjson"
        ghost_disps = [{"fid": h["fid"], "action": "distinct", "why": why13}
                       for row in ghost["neighbors"]["by_fact"] for h in row.get("hot", [])]
        led_g.write_text(_canon({"kind": "human_signed",
                                 "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
                                 "packet_hash": ghost["packet_hash"], "signer": "伪造",
                                 "reason": "抹眼强签", "prev": GENESIS,
                                 "neighbors": ghost_disps}) + "\n", encoding="utf-8")
        p_g, _st_g = check(led_g, pol, store, is_committed=lambda _rel: False,
                           audit_face=face13, audit_snap=after_agt13)
        rec("红线六可杀·抹掉在役提名者让它静默缺席即红（配置说在役，清单缺员；签名面另被注入防线顶回）",
            r_g["decision"] == "REFUSED"
            and any("眼睛清单缺在役眼" in x and "eye-scripted-judge" in x for x in p_g),
            f"sign={r_g.get('reason', '')[:60]}｜audit={'；'.join(x for x in p_g if '在役眼' in x)[:100]}")

        bare = copy.deepcopy(packet_agt13)
        bare["neighbors"] = {"sim": bare["neighbors"]["sim"],
                             "topk": bare["neighbors"]["topk"],
                             "by_fact": [{"fact_id": r["fact_id"], "entries": r["entries"]}
                                         for r in bare["neighbors"]["by_fact"]]}
        _rehash(bare)
        (store / "D1-BARE-EYE.json").write_text(
            json.dumps(bare, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        led_b = td / "bare.ndjson"
        bare_disps = [{"fid": e["fid"], "action": "distinct", "why": why13}
                      for row in bare["neighbors"]["by_fact"] for e in row["entries"][:3]]
        led_b.write_text(_canon({"kind": "human_signed",
                                 "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
                                 "packet_hash": bare["packet_hash"], "signer": "伪造",
                                 "reason": "缺清单强签", "prev": GENESIS,
                                 "neighbors": bare_disps}) + "\n", encoding="utf-8")
        p_b, _st_b = check(led_b, pol, store, is_committed=lambda _rel: False,
                           audit_face=face13, audit_snap=after_agt13)
        rec("红线六可杀·现版包缺眼睛清单即红（eyes 节是必带件）",
            any("缺眼睛清单" in x for x in p_b),
            "；".join(x for x in p_b if "眼睛清单" in x)[:120])

    # anchored 眼录音对表负正例（临时录音面；llm 眼用剧本 transport 造真录音）
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        recs_dir = td / "eye-recordings"
        parts13 = {"label": "上下文只记引用",
                   "gloss": "上下文箱里的大块内容换成可解指针与短预览，全文原文放物件库。",
                   "claim": "上下文箱里的大块内容只记引用。"}
        fx = _LlmJudge(epol, transport=eyes_mod._scripted_transport)
        fx_noms = fx.nominate({"expr": "record(ctx(a, t)) → cited(ctx(a, t))", **parts13,
                               "recordings_dir": recs_dir}, [])
        rh13 = fx_noms[0]["response_hash"]
        rec("anchored 通路·剧本演员代跑落录音（fixture=true）＋指纹自洽＋提名回放",
            [n["fid"] for n in fx_noms] == ["EVI-03"]
            and not eyes_mod.verify_recording(rh13, recs_dir)
            and (recs_dir / f"{rh13[3:]}.json").is_file(),
            rh13)
        # 包内假哈希（录音不在场）→ 红；缺席而有提名 → 红（内存直接喂 audit_neighbors）
        fake_nb = {"sim": probe.SIM_NAMEPLATE, "topk": 8,
                   "eye_policy": epol["_version"],
                   "eyes": packet_agt13["neighbors"]["eyes"],
                   "by_fact": [{"fact_id": "AGT-13", "entries": row13["entries"],
                                "hot": row13["hot"],
                                "nominations": [{"fid": "EVI-03", "by": "eye-llm-judge",
                                                 "why": "假哈希",
                                                 "response_hash": "rh:deadbeef00000000"}]}]}
        fake_doc = {"changes": packet_agt13["changes"], "neighbors": fake_nb}
        fake_ev = {"packet_hash": "ph:fake", "neighbors": hot_disps(packet_agt13, why=why13)}
        probs_fake = audit_neighbors(fake_ev, fake_doc, pol, face=face13, snap=after_agt13)
        rec("红线六可杀·anchored 提名响应哈希入包而录音不在场即红",
            any("录音不在场" in x for x in probs_fake), "；".join(probs_fake[:3]))
        absent_nb = copy.deepcopy(fake_nb)
        absent_nb["eyes"] = [dict(e, status="absent", reason="端点不可达")
                             if e["id"] == "eye-llm-judge" else e
                             for e in absent_nb["eyes"]]
        probs_absent = audit_neighbors(fake_ev, {"changes": packet_agt13["changes"],
                                                 "neighbors": absent_nb}, pol,
                                       face=face13, snap=after_agt13)
        rec("红线六可杀·眼睛清单记缺席而包内却有它的提名即红（缺席不得提名）",
            any("缺席不得提名" in x for x in probs_absent), "；".join(probs_absent[:3]))
        # 真录音对表过：eye list 记 present＋提名带真哈希 → 该项零红（其余面照常查）
        present_nb = copy.deepcopy(fake_nb)
        present_nb["eyes"] = [dict(e, status="present") if e["id"] == "eye-llm-judge" else e
                              for e in present_nb["eyes"]]
        present_nb["by_fact"][0]["nominations"] = list(row13["nominations"]) + [
            {"fid": "EVI-03", "by": "eye-llm-judge",
             "why": [n for n in fx_noms if n["fid"] == "EVI-03"][0]["why"],
             "response_hash": rh13}]
        probs_present = audit_neighbors(
            fake_ev, {"changes": packet_agt13["changes"], "neighbors": present_nb}, pol,
            face=face13, snap=after_agt13)
        rec("红线六正例·anchored 眼读录音对表过（在场＋真哈希＋提名与录音相符→该项零红）",
            not any("录音" in x or "缺席不得提名" in x for x in probs_present),
            "；".join(probs_present[:3]))

    # —— E1 正例：改一条旧公式表达式（内容类，证据签；不再是 D2 ruling）——
    after2 = copy.deepcopy(before)
    after2["facts"]["THM-02"]["expression"] = "a ≠ b"
    after2["facts"]["THM-02"]["identity"] = "si:" + "f" * 16
    cls2 = classify(before, after2, pol)
    rec("E1 正例·改旧公式表达式判 E1（处置 evidence，不人签）",
        cls2["tier"] == "E1" and cls2["disposition"] == "evidence",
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
    rec("六件套正例·波及闭包点名全部直接下游（THM-03 ← RT-05）",
        set(consumers[hub]) <= set(packet3["blast_closure"])
        and hub not in packet3["blast_closure"],
        f"closure={packet3['blast_closure']} 期望含 {consumers[hub]}")
    rec("六件套正例·改表达式即进查重比对（判重结论报无撞或点名）",
        [d["fact_id"] for d in packet3["dedup_scan"]] == [hub]
        and packet3["dedup_scan"][0]["verdict"] == "无撞",
        _canon(packet3["dedup_scan"]))
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        led = td / "signoffs.ndjson"
        r2 = sign_d0(before, after2, pol, led)
        rec("E1 负例·不许 auto_signed（拒签且零落账）",
            r2["decision"] == "REFUSED" and not led.exists(), r2.get("reason", ""))
        pm = {"id": pol["policy"]["id"], "version": pol["_version"]}
        basis2 = {"facts": n, "identities_stable": n - 1,
                  "identities_digest": "idx:" + "0" * 16,
                  "closure_digest": "cl:" + "0" * 16,
                  "dedup_digest": "dd:" + "0" * 16,
                  "lint_digest": "gl:" + "0" * 16,
                  "rt_digest": "rt:" + "0" * 16,
                  "neighbors_digest": "nb:" + "0" * 16}
        # 假签一：如实带 D2 档 → 红线二（非 auto 档出现 auto_signed）
        forged = _build_event(pm, cls2["tier"], cls2["disposition"], basis2,
                              [{"fact_id": "THM-02", "kinds": ["expression"]}], GENESIS)
        f1 = td / "forged1.ndjson"
        f1.write_text(_canon(forged) + "\n", encoding="utf-8")
        pf1, _ = check(f1, pol)
        rec("红线二可杀·内容类档强写 auto_signed 即红", any("非 auto 档" in x for x in pf1),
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

    # —— 政策信号面（T1）：三类文件（*-policy.toml／signoff-policy.toml／gate-wiring.toml）
    #    内容变 → policy_changed 落 D1（方向类，要人签）；别的文件不触发。
    #    夹具只改内存快照的政策面，不碰盘。 ——
    after_pol = copy.deepcopy(before)
    old_sha = after_pol["policies"].get("core/law/signoff-policy.toml", "")
    after_pol["policies"]["core/law/signoff-policy.toml"] = (
        old_sha[:-1] + ("0" if old_sha[-1:] != "0" else "1"))
    cls_pol = classify(before, after_pol, pol)
    rec("政策信号正例·signoff-policy.toml 改一字判 D1（要签核包）",
        cls_pol["tier"] == "D1" and cls_pol["disposition"] == "packet"
        and cls_pol["signals"]["policy_changed"]
        and [c["kinds"] for c in cls_pol["changes"]
             if c["fact_id"] == "policy:core/law/signoff-policy.toml"]
        == [["policy_changed"]],
        f"tier={cls_pol['tier']} disposition={cls_pol['disposition']}")
    after_gw = copy.deepcopy(before)
    gw_sha = after_gw["policies"].get("core/law/gate-wiring.toml", "")
    after_gw["policies"]["core/law/gate-wiring.toml"] = (
        gw_sha[:-1] + ("0" if gw_sha[-1:] != "0" else "1"))
    cls_gw = classify(before, after_gw, pol)
    rec("政策信号正例·gate-wiring.toml 也在分类面（三类文件之一）",
        cls_gw["tier"] == "D1" and cls_gw["signals"]["policy_changed"],
        f"tier={cls_gw['tier']}")
    after_other = copy.deepcopy(before)
    after_other["policies"]["core/law/terms.toml"] = "not-a-policy-file"
    cls_other = classify(before, after_other, pol)
    rec("政策信号负例·非三类文件变化不触发 policy_changed（D0 照旧）",
        not cls_other["signals"]["policy_changed"] and cls_other["tier"] == "D0",
        f"tier={cls_other['tier']}")

    # —— 代签授权正负例（RUL sign-mandate）：人签一次范围，机器在范围内代签。
    #    全程临时授权状账本／包仓／证据包仓，不碰生产账。 ——
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        sign_led = td / "signoffs.ndjson"
        mand_led = td / "sign-mandates.ndjson"
        pack_store = td / "signoff-packets"
        ev_store = td / "evidence-packets"
        pack_store.mkdir()
        ev_store.mkdir()

        ev_packet = build_evidence_pack(before, after_sym, cls_sym, pol,
                                        witness_runner=_w_ok, derive_runner=_d_ok,
                                        lean_runner=_l_ok, rebases=[])
        ev_packet["packet_hash"] = _evidence_hash(
            ev_packet["policy"], ev_packet["tier"], ev_packet["disposition"],
            ev_packet["basis"], ev_packet["changes"], ev_packet["evidence"]["digest"])
        write_evidence_packet(ev_packet, "E1-SYM", pol, store=ev_store)

        grant = grant_mandate("夹具授权人", "夹具代签者", ["E1"], ["symbols_changed"],
                              "2026-01-01", "2027-12-31", 5, "夹具：E1 代签",
                              policy=pol, ledger_path=mand_led,
                              signoff_ledger=sign_led, packet_store=pack_store)
        mid = grant["mandate"]["mandate_id"]
        rec("代签正例·授权状本身人签（human_signed 事件＋mp: 包哈希）",
            grant["decision"] == "GRANTED"
            and grant["human_event"]["kind"] == "human_signed"
            and grant["human_event"]["packet_hash"].startswith("mp:")
            and grant["packet"]["packet_hash"] == grant["human_event"]["packet_hash"],
            grant.get("reason", ""))

        # 生产事故补丁：mp: 包落标准包仓（与 ph: 同仓），包仓校验按 kind 分派 schema。
        # 正例：不被六件套 schema 误杀；负例：字段多/少一个照样红（没放宽）。
        mand_seen = _scan_mandate_packets(pack_store)
        p_std, _n_std = check_packets(pack_store, pol)
        rec("包仓分派正例·mp: 包在标准包仓按授权状闭集校验（不被六件套误杀）",
            grant["packet"]["packet_hash"] in mand_seen
            and grant["human_event"]["packet_hash"] in mand_seen
            and not p_std, "；".join(p_std[:3]))
        bad_extra = copy.deepcopy(grant["packet"])
        bad_extra["extra_field"] = "夹具：多一个字段"
        bad_store = td / "bad-mandate-packets"
        bad_store.mkdir()
        write_mandate_packet(bad_extra, pol, store=bad_store)
        p_extra, _ = check_packets(bad_store, pol)
        bad_missing = copy.deepcopy(grant["packet"])
        bad_missing.pop("scope")
        (bad_store / "missing.json").write_text(
            json.dumps(bad_missing, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        p_missing, _ = check_packets(bad_store, pol)
        rec("包仓分派负例·mp: 包字段多/少一个照样红（闭集没放宽）",
            any("字段不符闭集" in x and "多" in x for x in p_extra)
            and any("字段不符闭集" in x and "少" in x for x in p_missing),
            f"多字段：{'；'.join(p_extra[:1])}｜少字段：{'；'.join(p_missing[:1])}")
        r_ok = delegated_sign(ev_packet["packet_hash"], mid, "夹具代签者", "范围内代签",
                              policy=pol, ledger_path=sign_led, mandate_ledger=mand_led,
                              packet_dir=pack_store, evidence_packet_dir=ev_store,
                              today="2026-06-01")
        rec("代签正例·范围内＋七件齐＝代签成功、状态绿、事件可回溯授权状",
            r_ok["decision"] == "SIGNED" and r_ok["status"] == "evidenced"
            and r_ok["event"]["kind"] == DELEGATED_KIND
            and r_ok["event"].get("mandate_id") == mid
            and r_ok["event"]["mandate"]["id"] == mid
            and r_ok["event"]["mandate"]["packet_hash"] == grant["packet"]["packet_hash"]
            and r_ok["event"]["evidence"]["missing"] == []
            and len(sign_led.read_text(encoding="utf-8").splitlines()) == 2,
            r_ok.get("reason", ""))
        # mandate_id schema（T1）：新行带顶层 mandate_id；历史无该键的行显式豁免 legacy。
        lines_ok = sign_led.read_text(encoding="utf-8").splitlines()
        legacy_ev = json.loads(lines_ok[1])
        legacy_ev.pop("mandate_id")
        legacy_led = td / "legacy-delegated.ndjson"
        legacy_led.write_text("\n".join([lines_ok[0], _canon(legacy_ev)]) + "\n",
                              encoding="utf-8")
        p_legacy, st_legacy = check(legacy_led, pol, pack_store,
                                    is_committed=lambda _rel: False,
                                    mandate_ledger=mand_led,
                                    evidence_packet_dir=ev_store)
        rec("代签 schema 正例·历史无 mandate_id 的行显式豁免并注 legacy（不追改旧行）",
            not p_legacy and st_legacy.get("delegated_legacy") == 1
            and st_legacy.get("delegated_signed") == 1,
            f"legacy={st_legacy.get('delegated_legacy')}；{'；'.join(p_legacy[:3])}")
        bad_mid_ev = json.loads(lines_ok[1])
        bad_mid_ev["mandate_id"] = "m:" + "0" * 16
        bad_mid_led = td / "bad-mid.ndjson"
        bad_mid_led.write_text("\n".join([lines_ok[0], _canon(bad_mid_ev)]) + "\n",
                               encoding="utf-8")
        p_badmid, _ = check(bad_mid_led, pol, pack_store,
                            is_committed=lambda _rel: False,
                            mandate_ledger=mand_led,
                            evidence_packet_dir=ev_store)
        rec("代签 schema 可杀·mandate_id 与 mandate.id 不符即红",
            any("mandate_id 与 mandate.id 不符" in x for x in p_badmid),
            "；".join(p_badmid[:3]))
        rec("代签正例·常驻黄提醒报有效授权张数、档位与到期",
            "1 张有效" in format_mandate_line(load_mandates(mand_led)[0],
                                              load_events(sign_led)[0], today="2026-06-01"),
            format_mandate_line(load_mandates(mand_led)[0],
                                load_events(sign_led)[0], today="2026-06-01"))

        # 负例①：范围外拒绝
        g2 = grant_mandate("夹具授权人", "夹具代签者", ["E2"], ["facts_removed"],
                           "2026-01-01", "2027-12-31", 5, "夹具：只授 E2",
                           policy=pol, ledger_path=mand_led,
                           signoff_ledger=sign_led, packet_store=pack_store)
        r_scope = delegated_sign(ev_packet["packet_hash"], g2["mandate"]["mandate_id"],
                                 "夹具代签者", "越界代签", policy=pol,
                                 ledger_path=sign_led, mandate_ledger=mand_led,
                                 packet_dir=pack_store, evidence_packet_dir=ev_store,
                                 today="2026-06-01")
        rec("代签负例①·范围外（E1 包 vs 只授 E2）即拒签并点名越界",
            r_scope["decision"] == "REFUSED" and "越界" in r_scope.get("reason", ""),
            r_scope.get("reason", ""))

        # 负例②：已撤销拒绝
        g3 = grant_mandate("夹具授权人", "夹具代签者", ["E1"], ["symbols_changed"],
                           "2026-01-01", "2027-12-31", 5, "夹具：待撤销",
                           policy=pol, ledger_path=mand_led,
                           signoff_ledger=sign_led, packet_store=pack_store)
        mid3 = g3["mandate"]["mandate_id"]
        rev = revoke_mandate(mid3, "夹具授权人", "夹具：撤销即失效", policy=pol,
                             ledger_path=mand_led, signoff_ledger=sign_led,
                             packet_store=pack_store, today="2026-06-01")
        r_rev = delegated_sign(ev_packet["packet_hash"], mid3, "夹具代签者", "撤后仍签",
                               policy=pol, ledger_path=sign_led, mandate_ledger=mand_led,
                               packet_dir=pack_store, evidence_packet_dir=ev_store,
                               today="2026-06-01")
        rec("代签负例②·已撤销拒绝（撤销立即生效）",
            rev["decision"] == "REVOKED" and r_rev["decision"] == "REFUSED"
            and "revoked" in r_rev.get("reason", ""), r_rev.get("reason", ""))

        # K1·代签也是签（RUL drift-attribution §五）：delegated_signed 落账成功＝归因
        # 来源；被拒签（撤销／越界／过期）不落账，不算。
        k1_ph = ev_packet["packet_hash"]
        chain_deleg = {"packet_hash": k1_ph,
                       "identity_table": [[k1_fid, k1_b, k1_c]]}
        signed_deleg = signed_drift_docs(load_events(sign_led)[0],
                                         {k1_ph: ("K1-DELEG", chain_deleg)})
        attr_deleg: list = []
        probs_deleg = audit_neighbors(k1_hot_event, drift_doc, pol, face=face_k1,
                                      snap=snap_k1, identity_map=ident_k1,
                                      drift_edges=drift_edges_from(signed_deleg),
                                      attributions=attr_deleg, audited_tag="K1-代签")
        rec("K1 代签正例·delegated_signed 包记 B→C、现语料 C → 不红且记归因",
            [t for t, _d in signed_deleg] == ["K1-DELEG"]
            and not any("重算漂移" in x for x in probs_deleg)
            and any(a["fact_id"] == k1_fid and a["from"] == k1_b
                    and a["to"] == k1_c for a in attr_deleg),
            f"来源={[t for t, _d in signed_deleg]}；红={probs_deleg[:1]}；"
            f"归因={len(attr_deleg)}")
        k1_rev_ph = "ph:" + "9" * 16
        rev_chain = {"packet_hash": k1_rev_ph,
                     "identity_table": [[k1_fid, k1_b, k1_c]]}
        signed_rev = signed_drift_docs(load_events(sign_led)[0],
                                       {k1_rev_ph: ("K1-REVOKED", rev_chain)})
        probs_rev = audit_neighbors(k1_hot_event, drift_doc, pol, face=face_k1,
                                    snap=snap_k1, identity_map=ident_k1,
                                    drift_edges=drift_edges_from(signed_rev),
                                    attributions=[], audited_tag="K1-撤销代签")
        rec("K1 代签负例·授权已撤销（拒签未落账）不算归因 → 红点名缺链",
            r_rev["decision"] == "REFUSED" and signed_rev == []
            and any("缺链" in x and k1_b in x and k1_c in x for x in probs_rev),
            f"拒签={r_rev['decision']}；来源={signed_rev}；红={probs_rev[:1]}")

        # 负例③：过期拒绝
        g4 = grant_mandate("夹具授权人", "夹具代签者", ["E1"], ["symbols_changed"],
                           "2020-01-01", "2020-12-31", 5, "夹具：已过期",
                           policy=pol, ledger_path=mand_led,
                           signoff_ledger=sign_led, packet_store=pack_store)
        r_exp = delegated_sign(ev_packet["packet_hash"], g4["mandate"]["mandate_id"],
                               "夹具代签者", "过期仍签", policy=pol,
                               ledger_path=sign_led, mandate_ledger=mand_led,
                               packet_dir=pack_store, evidence_packet_dir=ev_store,
                               today="2026-06-01")
        rec("代签负例③·过期拒绝（到期即失效）",
            r_exp["decision"] == "REFUSED" and "expired" in r_exp.get("reason", ""),
            r_exp.get("reason", ""))

        # 负例④：代签者不得再授权（套娃拒绝）
        g5 = grant_mandate("夹具代签者", "夹具第三方", ["E1"], ["symbols_changed"],
                           "2026-01-01", "2027-12-31", 5, "夹具：套娃授权",
                           policy=pol, ledger_path=mand_led,
                           signoff_ledger=sign_led, packet_store=pack_store)
        rec("代签负例④·代签者不得再授权（套娃拒绝）",
            g5["decision"] == "REFUSED" and "套娃" in g5.get("reason", ""),
            g5.get("reason", ""))

        # 负例⑤：动公理未点名拒绝（D1 包，授权状只点名 AX-ALPHA）
        ax_id2 = sorted(before["axioms"])[0]
        after_ax2 = copy.deepcopy(before)
        after_ax2["axioms"][ax_id2] = str(after_ax2["axioms"][ax_id2]) + " "
        cls_ax2 = classify(before, after_ax2, pol)
        packet_ax = build_packet(before, after_ax2, cls_ax2, pol)
        packet_ax["packet_hash"] = _packet_hash(_hashed_body(
            packet_ax["policy"], packet_ax["tier"], packet_ax["disposition"],
            packet_ax["basis"], packet_ax["changes"]))
        packet_ax["content_hash"] = _content_hash(packet_ax)
        (pack_store / "D1-AX.json").write_text(
            json.dumps(packet_ax, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        named = "AX-ALPHA" if ax_id2 != "AX-ALPHA" else "AX-APPEND"
        g6 = grant_mandate("夹具授权人", "夹具代签者", ["D1"], ["axioms_changed"],
                           "2026-01-01", "2027-12-31", 5, "夹具：D1 点名",
                           axioms=[named], policy=pol, ledger_path=mand_led,
                           signoff_ledger=sign_led, packet_store=pack_store)
        r_ax = delegated_sign(packet_ax["packet_hash"], g6["mandate"]["mandate_id"],
                              "夹具代签者", "未点名动公理", policy=pol,
                              ledger_path=sign_led, mandate_ledger=mand_led,
                              packet_dir=pack_store, evidence_packet_dir=ev_store,
                              today="2026-06-01")
        rec("代签负例⑤·动公理未点名拒绝（逐条点名，不许写「全部」）",
            r_ax["decision"] == "REFUSED" and "未逐条点名" in r_ax.get("reason", "")
            and ax_id2 in r_ax.get("reason", ""), r_ax.get("reason", ""))

        # 负例⑥：证据缺①拒绝（七件缺一不签）
        bad_packet = copy.deepcopy(ev_packet)
        bad_packet["evidence"]["items"]["witness_bidirectional"] = {
            "ok": False, "rows": [], "missing": ["FIXTURE"]}
        bad_packet["evidence"]["missing"] = ["witness_bidirectional"]
        bad_packet["evidence"]["digest"] = "ed:" + sha16(_canon(bad_packet["evidence"]["items"]))
        bad_packet["packet_hash"] = _evidence_hash(
            bad_packet["policy"], bad_packet["tier"], bad_packet["disposition"],
            bad_packet["basis"], bad_packet["changes"], bad_packet["evidence"]["digest"])
        write_evidence_packet(bad_packet, "E1-MISS1", pol, store=ev_store)
        r_miss = delegated_sign(bad_packet["packet_hash"], mid, "夹具代签者", "缺证据代签",
                                policy=pol, ledger_path=sign_led, mandate_ledger=mand_led,
                                packet_dir=pack_store, evidence_packet_dir=ev_store,
                                today="2026-06-01")
        rec("代签负例⑥·证据缺①拒绝（七件缺一不签，绝不降级）",
            r_miss["decision"] == "REFUSED" and "①" in r_miss.get("reason", ""),
            r_miss.get("reason", ""))

        # 负例⑦：内容类包缺证据走人签路径 → 必须拒（人签不得成为逃生口）
        human_packet = build_packet(before, after_sym, cls_sym, pol)
        human_packet["packet_hash"] = _packet_hash(_hashed_body(
            human_packet["policy"], human_packet["tier"], human_packet["disposition"],
            human_packet["basis"], human_packet["changes"]))
        human_packet["content_hash"] = _content_hash(human_packet)
        (pack_store / "E1-HUMAN.json").write_text(
            json.dumps(human_packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        r_human = sign_packet(human_packet["packet_hash"], by="夹具签名人",
                              reason="内容类缺证据人签", ledger_path=sign_led,
                              policy=pol, packet_dir=pack_store, snap=after_sym)
        rec("人签不得成为缺证据逃生口·内容类包人签同样拒（不许绕过七件）",
            r_human["decision"] == "REFUSED"
            and "不许人签绕过" in r_human.get("reason", ""), r_human.get("reason", ""))

        # 负例⑧：授权状本身／撤销不得代签（四类禁区）
        r_self = delegated_sign(grant["packet"]["packet_hash"], mid, "夹具代签者",
                                "代签授权状", policy=pol, ledger_path=sign_led,
                                mandate_ledger=mand_led, packet_dir=pack_store,
                                evidence_packet_dir=ev_store, today="2026-06-01")
        rec("代签负例⑧·授权状本身永不代签（四类禁区先于范围）",
            r_self["decision"] == "REFUSED" and "授权状本身" in r_self.get("reason", ""),
            r_self.get("reason", ""))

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
        from page_ledger.errors import PageLedgerError  # noqa: PLC0415
        try:
            problems, stats = check()
        except PageLedgerError as e:
            # R122.2：页账形态无页根→单行 JSON reject＋退 1（不裸 traceback）
            print(json.dumps({"tool": "signoff", "status": "reject",
                              "detail": {"reason": str(e)}, "forms_pending": []},
                             ensure_ascii=False))
            return 1
    else:
        problems, stats = ["政策件不可载"], {"events": 0}
    results.append((f"签核台账与包仓五红线（{DEFAULT_LEDGER.relative_to(ROOT)} "
                    f"{stats.get('events', 0)} 事件；包仓 {stats.get('packets', 0)} 包）",
                    not problems, "；".join(problems[:5])))

    assets = stats.get("assets") or {}
    arows = assets.get("rows") or []
    results.append((f"资产声明 vs 现盘（{assets.get('total', 0)} 条；已签 "
                    f"{assets.get('signed', 0)}／漂移 {assets.get('drift', 0)}／未签 "
                    f"{assets.get('unsigned', 0)}／缺失 {assets.get('missing', 0)}）",
                    not assets.get("problems"),
                    "；".join(assets.get("problems", [])[:5])))
    if arows:
        print("  资产声明 vs 现盘：")
        for row in arows:
            mark = {"signed": "ok", "drift": "drift",
                    "missing": "missing", "unsigned": "unsigned"}.get(
                        row.get("status"), row.get("status"))
            print(f"    [{mark}] {row['id']} {row['path']}::{row['pointer']} "
                  f"= {row.get('current')!r}（{row.get('status')}）")

    if pol is not None:
        # 夹具自检（GRA-14 旧路面）钉 legacy 会话（R98.7 生产值笔配套）：夹具考的是
        # 旧台账 mechanics（落行/一包一决/撤单……），不随法源 [page.mode] 生产值
        # 漂移——生产值切页后本自检照旧考旧路面（进程内随进程亡，不写任何盘上件）。
        _fixture_session = {"SIH_LEDGER_MODE_SESSION": _canon({
            "read_mode": "legacy", "write_mode": "legacy_only",
            "ticket": "check-fixtures", "by": "signoff-check",
            "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})}
        _saved_session = {k: os.environ.get(k) for k in _fixture_session}
        os.environ.update(_fixture_session)
        try:
            results += _fixtures(pol)
        except Exception as e:  # noqa: BLE001  夹具崩＝红（眼睛面缺件即拒，不静默跳过）
            results.append((f"夹具可跑完（眼睛面缺件即红，不静默跳过：{type(e).__name__}）",
                            False, str(e)[:200]))
        finally:
            for k, old in _saved_session.items():
                if old is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = old

    passed = sum(1 for _, ok, _ in results if ok)
    for name, ok, detail in results:
        mark = "PASS" if ok else "FAIL"
        line = f"  [{mark}] {name}"
        if detail and not ok:
            line += f"   ← {detail}"
        print(line)
    print(f"\n  {passed}/{len(results)} 项通过")
    print(format_mandate_line())  # 代签授权常驻黄提醒：每次跑门必现，不阻塞。
    detail = {"fixtures": {"pass": passed, "total": len(results)},
              "ledger": stats}
    if pol is not None:
        detail["policy"] = {"id": pol["policy"]["id"], "version": pol["_version"],
                            "auto_tiers": sorted(auto_tiers(pol))}
    print(json.dumps({"tool": TOOL, "status": "ok" if passed == len(results) else "reject",
                      "detail": detail, "forms_pending": []}, ensure_ascii=False))
    return 0 if passed == len(results) else 1


def _cmd_sign(argv: list[str], kind: str) -> int:
    """sign/reject 子命令：人签/驳一个 D1 包（RUL preflight-screws §三＋probe-layers §三）。
    用法：signoff.py sign <packet_hash> --by <签名人> --reason <理由>
                  [--neighbor "<fid>:distinct:<why>" | --neighbor "<fid>:withdraw"
                   | --neighbor "<fid>:escalate"]…（reject 同形，不带 --neighbor）。
    代签：signoff.py sign <packet_hash> --delegate <m:…> --actor <代签者> --reason <理由>
    （给了 --delegate 即走代签路由；不降级成普通签）。"""
    ph, by, reason, disps, usage_err = None, None, None, [], None
    delegate, actor = None, None
    rest = list(argv)
    if not rest:
        return emit("usage", f"{TOOL}.py {'sign' if kind == 'human_signed' else 'reject'}"
                             " <packet_hash> --by <签名人> --reason <理由>"
                             " [--delegate <m:…> --actor <代签者>]"
                             " [--neighbor <fid>:distinct:<why>|<fid>:withdraw|<fid>:escalate]…", 2)
    ph = rest.pop(0)
    while rest:
        a = rest.pop(0)
        if a == "--by" and rest:
            by = rest.pop(0)
        elif a == "--reason" and rest:
            reason = rest.pop(0)
        elif a == "--delegate" and rest:
            delegate = rest.pop(0)
        elif a == "--actor" and rest:
            actor = rest.pop(0)
        elif a == "--neighbor" and rest:
            entry, err = _parse_disposition(rest.pop(0))
            if err:
                usage_err = err
            else:
                disps.append(entry)
        else:
            usage_err = f"不认识的参数 {a!r}（--by／--reason／--delegate／--actor／--neighbor）"
    if usage_err:
        return emit("usage", usage_err, 2)
    if delegate:
        if kind != "human_signed":
            return emit("refused", {"packet_hash": ph,
                                    "reason": "驳包不走代签（reject 只能人做）"}, 1)
        if disps:
            return emit("refused", {"packet_hash": ph,
                                    "reason": "代签不带近邻处置（处置归人）"}, 1)
        r = delegated_sign(ph, delegate, actor or "", reason or "")
        if r["decision"] == "REFUSED":
            return emit("refused", {"packet_hash": ph, "delegate": delegate,
                                    "reason": r["reason"],
                                    "missing": r.get("missing", []),
                                    "ledger": str(DEFAULT_LEDGER.relative_to(ROOT))}, 1)
        ev = r["event"]
        print(f"  已落 {ev['kind']}：{ev['packet_hash']}｜代签者 {ev['actor']}｜"
              f"授权 {ev['mandate']['id']}（principal {ev['mandate']['principal']}）｜"
              f"用次 {r['used']}/{r['max_uses']}｜prev {ev['prev'][:11]}…")
        return emit("ok", {"event": ev, "status": r["status"],
                           "used": r["used"], "max_uses": r["max_uses"],
                           "ledger": str(DEFAULT_LEDGER.relative_to(ROOT))}, 0)
    if actor:
        return emit("usage", "给了 --actor 但缺 --delegate（代签须同时点名授权状）", 2)
    r = sign_packet(ph, by or "", reason or "", kind=kind, dispositions=disps)
    if r["decision"] == "REFUSED":
        return emit("refused", {"packet_hash": ph, "reason": r["reason"],
                                "pending": r.get("pending", []),
                                "ledger": str(DEFAULT_LEDGER.relative_to(ROOT))}, 1)
    ev = r["event"]
    if r["decision"] in ("BLOCKED", "ESCALATED"):
        print(f"  已落 {ev['kind']}：{ev['packet_hash']}｜签名人 {ev['signer']}｜"
              f"prev {ev['prev'][:11]}…")
        return emit(r["decision"].lower(), {"event": ev, "reason": r.get("reason", ""),
                                            "ledger": str(DEFAULT_LEDGER.relative_to(ROOT))}, 1)
    if r.get("voluntary_off_record"):
        print(f"  注：自愿处置 {'、'.join(r['voluntary_off_record'])} 不在包内记录清单——"
              f"审计（红线六）只认包内清单，此行须撤（retract）或下次免自愿")
    print(f"  已落 {ev['kind']}：{ev['packet_hash']}｜签名人 {ev['signer']}｜prev {ev['prev'][:11]}…")
    return emit("ok", {"event": ev, "ledger": str(DEFAULT_LEDGER.relative_to(ROOT))}, 0)


def _cmd_asset(argv: list[str]) -> int:
    """asset 子命令：读资产声明 → 校验现值 == 声明值 → 产包进包仓（批 87）。
    用法：signoff.py asset <声明 id>（如 A1）；签名仍走 sign <packet_hash>。"""
    if len(argv) != 1 or not argv[0].strip():
        return emit("usage", f"{TOOL}.py asset <声明 id>（如 A1；签名仍走 sign <packet_hash>）", 2)
    aid = argv[0].strip()
    try:
        packet, path = write_asset_packet(aid)
    except AssetError as e:
        return emit("refused", {"asset": aid, "reason": str(e)}, 1)
    detail = _asset_detail(packet) or {}
    try:
        shown = path.relative_to(ROOT).as_posix()
    except ValueError:
        shown = path.name
    print(f"  已产资产包：{packet['packet_hash']}｜{aid} {detail.get('path')}::"
          f"{detail.get('pointer')} = {detail.get('value')!r}｜sha256 "
          f"{str(detail.get('file_sha256'))[:12]}…")
    return emit("ok", {"asset": aid, "packet_hash": packet["packet_hash"],
                       "packet": shown, "value": detail.get("value"),
                       "file_sha256": detail.get("file_sha256")}, 0)


def _cmd_retract(argv: list[str]) -> int:
    """retract 子命令：撤一条台账事件（tombstone，不删行——误事件闭集修正正路）。
    用法：signoff.py retract <ev:行指纹 | packet_hash> --by <签发人> --reason <撤因>。
    引用 packet_hash 而多行同包时拒撤并回报候选行指纹（换 ev: 指纹逐行撤）。"""
    if not argv:
        return emit("usage", f"{TOOL}.py retract <ev:行指纹|packet_hash> --by <签发人>"
                             " --reason <撤因>", 2)
    ref, by, reason, usage_err = argv[0], None, None, None
    rest = list(argv[1:])
    while rest:
        a = rest.pop(0)
        if a == "--by" and rest:
            by = rest.pop(0)
        elif a == "--reason" and rest:
            reason = rest.pop(0)
        else:
            usage_err = f"不认识的参数 {a!r}（--by／--reason）"
    if usage_err:
        return emit("usage", usage_err, 2)
    r = retract_event(ref, by or "", reason or "")
    if r["decision"] == "REFUSED":
        return emit("refused", {"target": ref, "reason": r["reason"],
                                "candidates": r.get("candidates", []),
                                "ledger": str(DEFAULT_LEDGER.relative_to(ROOT))}, 1)
    ev = r["event"]
    if "line" in r:
        print(f"  已落 {ev['kind']}：撤 #{r['line']}（{r['target_kind']}｜{ev['packet_hash']}）｜"
              f"签发人 {ev['signer']}｜prev {ev['prev'][:11]}…（被撤行仍在账，可追查）")
        return emit("ok", {"event": ev, "retracted_line": r["line"],
                           "ledger": str(DEFAULT_LEDGER.relative_to(ROOT))}, 0)
    # 页-only 撤单（R115.2）：撤单页落页账，无旧台账「行号」概念——
    # 演练实抓（R130.3(4)）：页形态撤单打收执硬取 r['line'] 即 KeyError。
    print(f"  已落 {ev['kind']}：撤页（{r['target_kind']}｜{ev['packet_hash']}）｜"
          f"签发人 {ev['signer']}（被撤页仍在账，可追查）")
    return emit("ok", {"event": ev, "ledger": str(DEFAULT_LEDGER.relative_to(ROOT))}, 0)


def _cmd_mandate(argv: list[str]) -> int:
    """mandate list|grant|revoke（RUL sign-mandate）。
    用法：mandate list
          mandate grant --by <principal> --delegate <名> --scope E1,E2 --signals all
                        --from YYYY-MM-DD --to YYYY-MM-DD --max-uses N --reason <理由>
                        [--axioms AX-1,AX-2]（D1 必须逐条点名）
          mandate revoke <m:…> --by <principal> --reason <撤因>"""
    if not argv:
        return emit("usage", "mandate list │ mandate grant … │ mandate revoke <m:…> --by <人> --reason <理由>", 2)
    sub = argv[0]
    if sub == "list":
        mandates, problems = load_mandates()
        events, _bad = load_events(DEFAULT_LEDGER)
        retracted, _s, _f = _resolve_retractions(events)
        state = mandate_state(mandates)
        if not mandates:
            print("  授权状：零（机器无代签权）")
        for mid, st in sorted(state.items()):
            g = st["grant"]
            used = mandate_uses(events, mid, retracted)
            print(f"  {mid}  {st['status']:<8} principal={g['principal']} "
                  f"delegate={g['delegate']} scope={'/'.join(g['scope'])} "
                  f"signals={','.join(g['signals'])} {g['from']}～{g['to']} "
                  f"used={used}/{g['max_uses']}")
        for p in problems:
            print(f"  [RED] {p}")
        print(format_mandate_line(mandates, events))
        return emit("ok" if not problems else "reject",
                    {"mandates": len(state), "problems": problems}, 0 if not problems else 1)
    if sub == "grant":
        opts = {"by": None, "delegate": None, "scope": "", "signals": "",
                "from": None, "to": None, "max_uses": None, "reason": None,
                "axioms": ""}
        rest = list(argv[1:])
        while rest:
            a = rest.pop(0)
            key = a.lstrip("-").replace("-", "_")
            if key not in opts or not rest:
                return emit("usage", f"不认识的参数 {a!r}（--by／--delegate／--scope／"
                                     f"--signals／--from／--to／--max-uses／--reason／--axioms）", 2)
            opts[key] = rest.pop(0)
        if not all(opts[k] for k in ("by", "delegate", "scope", "signals", "from",
                                     "to", "max_uses", "reason")):
            return emit("usage", "grant 须给 --by／--delegate／--scope／--signals／"
                                 "--from／--to／--max-uses／--reason", 2)
        try:
            max_uses = int(opts["max_uses"])
        except ValueError:
            return emit("usage", "--max-uses 须为整数", 2)
        scope = [x.strip() for x in opts["scope"].split(",") if x.strip()]
        signals = (sorted(SIGNALS) if opts["signals"].strip().lower() == "all"
                   else [x.strip() for x in opts["signals"].split(",") if x.strip()])
        axioms = [x.strip() for x in opts["axioms"].split(",") if x.strip()]
        r = grant_mandate(opts["by"], opts["delegate"], scope, signals,
                          opts["from"], opts["to"], max_uses, opts["reason"], axioms)
        if r["decision"] == "REFUSED":
            return emit("refused", {"reason": r["reason"]}, 1)
        m = r["mandate"]
        print(f"  已发授权状 {m['mandate_id']}：{m['principal']} → {m['delegate']}｜"
              f"scope={'/'.join(m['scope'])}｜{m['from']}～{m['to']}｜"
              f"最多 {m['max_uses']} 次｜授权状包 {r['packet']['packet_hash']}（人签已落）")
        return emit("ok", {"mandate": m, "packet": r["packet"],
                           "packet_path": r["packet_path"]}, 0)
    if sub == "revoke":
        if len(argv) < 2:
            return emit("usage", "mandate revoke <m:…> --by <principal> --reason <撤因>", 2)
        mid = argv[1]
        by = reason = None
        rest = list(argv[2:])
        while rest:
            a = rest.pop(0)
            if a == "--by" and rest:
                by = rest.pop(0)
            elif a == "--reason" and rest:
                reason = rest.pop(0)
            else:
                return emit("usage", f"不认识的参数 {a!r}（--by／--reason）", 2)
        r = revoke_mandate(mid, by or "", reason or "")
        if r["decision"] == "REFUSED":
            return emit("refused", {"mandate_id": mid, "reason": r["reason"]}, 1)
        print(f"  已撤销授权状 {mid}（立即生效）：used={r['mandate']['used']}")
        return emit("ok", {"mandate": r["mandate"], "packet": r["packet"]}, 0)
    return emit("usage", f"不认识的 mandate 子命令 {sub!r}（list／grant／revoke）", 2)


def _cmd_page_shadow() -> int:
    """page-shadow 子命令：影子对账（旧 check vs 页 verifier），出零差证据。

    页根＝SIH_LEDGER_HOME（缺即红）；旗不参与——翻读面（SIH_SIGNOFF_PAGE_READ）前的
    显式证据面。退出码：0＝零差；1＝有差。"""
    import json as _json
    try:
        report = page_shadow_reconcile(
            packet_dirs=(DEFAULT_MANDATE_PACKET_STORE, DEFAULT_EVIDENCE_PACKET_STORE),
            mandate_ledger=DEFAULT_MANDATE_LEDGER)
    except Exception as e:  # noqa: BLE001  对账面崩＝红（页根缺席等 fail-closed）
        return emit("error", f"{type(e).__name__}: {e}", 1)
    print(f"  旧 check 红单 {len(report['old_problems'])} 条；"
          f"页 verifier 红单 {len(report['page_problems'])} 条"
          f"（页 {report.get('pages', 0)} 张）")
    for p in report["page_problems"][:5]:
        print(f"    [PAGE-RED] {p}")
    print(_json.dumps({"tool": TOOL, "status": "ok" if report["zero_diff"] else "reject",
                       "detail": {k: report[k] for k in
                                  ("old_problems", "page_problems", "zero_diff", "page_stats")},
                       "forms_pending": []}, ensure_ascii=False))
    return 0 if report["zero_diff"] else 1


def main(argv: list[str]) -> int:
    try:
        if argv[:1] == ["check"]:
            return cmd_check()
        if argv[:1] == ["sign"]:
            return _cmd_sign(argv[1:], kind="human_signed")
        if argv[:1] == ["reject"]:
            return _cmd_sign(argv[1:], kind="signoff_rejected")
        if argv[:1] == ["retract"]:
            return _cmd_retract(argv[1:])
        if argv[:1] == ["asset"]:
            return _cmd_asset(argv[1:])
        if argv[:1] == ["mandate"]:
            return _cmd_mandate(argv[1:])
        if argv[:1] == ["page-shadow"]:
            return _cmd_page_shadow()
        if not argv:
            return emit("usage", "signoff.py check │ sign <packet_hash> --by <人> --reason <理由>"
                                 " [--delegate <m:…> --actor <代签者>] [--neighbor …]"
                                 " │ reject <packet_hash> --by <人> --reason <理由>"
                                 " │ retract <ev:行指纹|packet_hash> --by <人> --reason <撤因>"
                                 " │ asset <声明 id> │ mandate list|grant|revoke"
                                 " │ page-shadow", 2)
        return emit("usage", "signoff.py check │ sign │ reject │ retract │ asset │ mandate"
                             " │ page-shadow", 2)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as e:
        return emit("error", f"{type(e).__name__}: {e}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
