#!/usr/bin/env python3
"""铁鸟设备族（ironbird devices）——七件按铭牌交付（core/law/device-plates.toml，RUL iron-bird-laws §三）。

执法面红线：设备只认铭牌，行为全部对得上法源编号，本件零私设规则——
  · ONT-01（基础件带口）／ONT-02（设备不认兄弟——七件零互相调用、零 import 彼此）：
    口名从铭牌 sig 机械读出（parse_plate_sig），供网关装配对表；
  · ONT-08／ONT-12（无输入即效应）：open_file／read_bytes／clock_pair 三件是效应件，
    按地面联试口径读夹具世界（非真 IO，限度见 RUL iron-bird-env §五）；
  · ONT-20（归一即输出规范且幂等）：normalize_text 归一再归一不变（自证面机械断言）；
  · THM-04（组件纯 ⟺ 每台设备纯）：pure(x) 正式定义候办，自证面以
    「纯件同输入两跑输出逐字同」最小口径执行；
  · ONT-24（纯设备不缩小不确定度）：值带 unc 槽随流传播（None＝零起步；
    效应件读世界所得入槽，纯件出口＝进口包络 inherit_unc——满足律的最小选择），
    网关在 dev.record 时断言该律（RUL preflight-screws §一）；
  · EVI-01（证据三值）：threshold_gate 判值口径同证据三值常量（本门只出 pass／fail）；
  · NPL-01（铭牌三格）／NPL-02（同口同规格登记即拒）：登记门自证机械断言。
效应件按「记录不重算」：读到的原始值连同不确定度一并入值（网关照 ONT-22 入账）。
每件带自证（attest）：给定夹具输入断言输出＝铭牌 spec 所言
（AX-REP 三律〔可逆／投影／幂等〕与 NPL 判重口径的最小执行面）。
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

IRONBIRD = Path(__file__).resolve().parent
# 引导（登记形·R129.1 第二步）：本包的家（设备面）进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(IRONBIRD.parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
import tide_poc as tp  # noqa: E402  复用同一套哈希机制（sha16／账本哈希链）

PLATES_PATH = ROOT / "core" / "law" / "device-plates.toml"
FIXTURES_DIR = IRONBIRD / "fixtures"
IRONBIRD_RULING = "iron-bird-laws"      # 七件铭牌的出处裁定（预登批）
CHUNK = 16                               # read_bytes 逐段读的段宽（机械常数，非规则）


class DeviceError(Exception):
    """设备报错不猜（铭牌 spec：拿不到文件即报错不猜；归一不幂等等违铭牌行为同此）。"""


# ==========================================================================
# 一、值：带口型与不确定度的匣子（口型＝plans.toml 装配声明的型；canon 供哈希链入账）
# ==========================================================================
class Val:
    """值匣子：type（口型）＋data（载荷）＋unc（不确定度，随流传播——ONT-24）。

    unc 的形（闭集）：None＝零不确定度；float＝单值不确定度；
    dict{字段名: float}＝多字段值各自的不确定度（效应件读世界所得，如 clock_pair 双源）。
    """

    __slots__ = ("type", "data", "unc")

    def __init__(self, type_: str, data, unc=None):
        self.type = type_
        self.data = data
        self.unc = unc


def _canon_data(d):
    if isinstance(d, bytes):
        return "b64:" + __import__("base64").b64encode(d).decode("ascii")
    if isinstance(d, dict):
        return {k: _canon_data(v) for k, v in d.items()}
    if isinstance(d, (list, tuple)):
        return [_canon_data(v) for v in d]
    return d


def canon_val(v: Val) -> str:
    """值的规范文本：口型＋载荷＋不确定度，键序确定——同一值必得同一串（哈希链的前提）。

    unc 恒占一键（None 记 null）：不确定度随值入哈希面，ONT-24 的执法对表才闭得住。
    """
    return json.dumps({"type": v.type, "data": _canon_data(v.data), "unc": _canon_data(v.unc)},
                      ensure_ascii=False, sort_keys=True)


def hash_val(v: Val) -> str:
    return tp.sha16(canon_val(v))


def hash_inputs(ins: dict) -> str:
    """ONT-22 的 hash(consumed(d))：整把输入（槽名→值）压一条。"""
    return tp.sha16(json.dumps({k: canon_val(v) for k, v in ins.items()},
                               ensure_ascii=False, sort_keys=True))


# —— 不确定度传播口径（ONT-24 执法面；RUL preflight-screws §一）——
# 只立「不缩小」（unc(out) ≥ unc(consumed) 的包络比较），不立传播公式：
# 设备侧输出取「进口不确定度的包络（逐值取最大）」＝满足律的最小选择，
# RSS 等真实传播公式候真实不确定度数据再修法。
def unc_envelope(unc) -> float:
    """不确定度的包络（元语言数值，可比大小）：None→0；float→自身；dict→逐键最大。"""
    if unc is None:
        return 0.0
    if isinstance(unc, dict):
        return max((float(v) for v in unc.values()), default=0.0)
    return float(unc)


def inputs_unc_max(ins: dict) -> float:
    """unc(consumed(d)) 的包络：整把输入逐值取最大（空输入＝0，效应件天然过）。"""
    return max((unc_envelope(v.unc) for v in ins.values()), default=0.0)


def field_unc(parent_unc, field: str):
    """从多字段值的不确定度里切出单字段那份（dict 才有；None/float 切不出＝None）。"""
    if isinstance(parent_unc, dict) and field in parent_unc:
        return parent_unc[field]
    return None


def inherit_unc(ins: dict):
    """非效应件出口不确定度＝进口包络（ONT-24 最小选择：不缩小、不加码）；
    包络为零记 None（零不确定度起步）。"""
    env = inputs_unc_max(ins)
    return None if env == 0 else env


def expect_face_value(src: str, doc: dict, fixture_name: str) -> Val:
    """夹具期望面读法（expect:* 闭集）：纯件定值，可由法源口径机械算出、造夹具时记录在案。

    预测侧（pcm.predict_step_value）与独立复算件（evidence.verify）共用这一处实现——
    两侧都独立于实测面（都不跑设备代码），一处实现防两侧漂移。
    """
    if src == "expect:normalized":
        return Val("Text", {"file": fixture_name, "text": doc["expect"]["normalized"]})
    if src == "expect:hits":
        return Val("命中列表", [{"file": h["file"], "pos": h["pos"]}
                               for h in doc["expect"]["hits"]])
    if src == "expect:age":
        return Val("偏差量", doc["expect"]["age"])
    if src == "expect:verdict":
        return Val("判定", doc["expect"]["verdict"])
    raise ValueError(f"期望面口径 {src!r} 不在闭集（expect:normalized/hits/age/verdict）")


# ==========================================================================
# 二、铭牌读法：sig 里「口：…（」一段机械切进出出口（NPL-01 的口格）
# ==========================================================================
def _slots(part: str) -> list[str]:
    part = part.strip()
    if part.startswith("(") and part.endswith(")"):
        return [s.strip() for s in part[1:-1].split(",") if s.strip()]
    return [part] if part else []


def parse_plate_sig(sig: str) -> dict:
    """机械切铭牌 sig 的口：nil＝效应件无输入（ONT-08／ONT-12）；元组＝多名口。"""
    m = re.search(r"口：(.+?)（", sig)
    if not m:
        raise DeviceError(f"铭牌 sig 读不出口：{sig!r}")
    left, arrow, right = m.group(1).strip().partition("→")
    if not arrow:
        raise DeviceError(f"铭牌 sig 无 → 分向：{sig!r}")
    ins = _slots(left)
    return {"in": [] if ins == ["nil"] else ins,
            "effect": ins == ["nil"],
            "out": _slots(right) if _slots(right) and len(_slots(right)) > 1
            else (_slots(right)[0] if _slots(right) else right.strip())}


def load_plates() -> dict[str, dict]:
    """读铭牌册（device-plates.toml），按出处裁铁鸟七件。"""
    doc = tomllib.loads(PLATES_PATH.read_text(encoding="utf-8"))
    return {p["id"]: p for p in doc.get("plate", [])
            if p.get("ruling") == IRONBIRD_RULING}


# ==========================================================================
# 三、七件设备：run(inputs: {槽名: Val}, ctx) -> Val（口对不对由网关 ONT-04 执，件内不猜）
# ==========================================================================
def _read_world(rel_path: str) -> dict:
    """效应件读夹具世界：只读打开（拿不到文件即报错不猜）。"""
    p = ROOT / rel_path
    if not p.is_file():
        raise DeviceError(f"拿不到文件：{rel_path}（铭牌 spec：报错不猜）")
    with open(p, "rb") as f:          # rb＝只读打开、不开写
        return tomllib.load(f)


def dev_open_file(inputs: dict, ctx: dict) -> Val:
    """open_file（效应：nil → Raw 的具体形＝文件源）——按路径把文件打开成可读字节源。"""
    if inputs:
        raise DeviceError("open_file 无输入口（ONT-08／ONT-12）")
    doc = _read_world(ctx["fixture_rel"])
    if "card" not in doc and "clock" not in doc:
        raise DeviceError(f"{ctx['fixture_rel']} 不是可读世界件（无 card／clock 节）")
    return Val("文件源", {"path": ctx["fixture_rel"], "name": ctx["fixture_name"]})


def dev_read_bytes(inputs: dict, ctx: dict) -> Val:
    """read_bytes（效应：文件源 → Bytes）——逐段读原始字节，不解码不改内容。"""
    src = inputs["文件源"]
    doc = _read_world(src.data["path"])
    if "card" not in doc:
        raise DeviceError(f"{src.data['path']} 无正文可读（缺 card.raw）")
    data = doc["card"]["raw"].encode("utf-8")
    out = b"".join(data[i:i + CHUNK] for i in range(0, len(data), CHUNK))  # 逐段读
    if out != data:
        raise DeviceError("分段拼回与整读不一致（不改内容之自检红）")
    return Val("Bytes", {"file": src.data["name"], "raw": out}, inherit_unc(inputs))


def _normalize(text: str) -> str:
    r"""小写化＋多空白归一（re \s 含全角空白 U+3000）；归一再归一不变（ONT-20）。"""
    return re.sub(r"\s+", " ", text.lower()).strip()


def dev_normalize_text(inputs: dict, ctx: dict) -> Val:
    """normalize_text（归一件：Bytes → Text）——解码与空白归一，归一再归一不变。"""
    b = inputs["Bytes"]
    norm = _normalize(b.data["raw"].decode("utf-8"))
    if _normalize(norm) != norm:
        raise DeviceError("归一不幂等（ONT-20）")
    return Val("Text", {"file": b.data["file"], "text": norm}, inherit_unc(inputs))


def dev_search_keyword(inputs: dict, ctx: dict) -> Val:
    """search_keyword（计算件：(Text, 关键词) → 命中列表）——机械字面匹配，不做语义检索。"""
    t = inputs["Text"].data
    kw = inputs["关键词"].data
    text, hits, i = t["text"], [], 0
    while True:                                  # 左到右、不重叠、全区间
        j = text.find(kw, i)
        if j < 0:
            break
        hits.append({"file": t["file"], "pos": j})
        i = j + len(kw)
    return Val("命中列表", hits, inherit_unc(inputs))


def dev_search_keyword_drift(inputs: dict, ctx: dict) -> Val:
    """回炉演练注入件（永不入正式批，只由 pcm --drill 注入步启用）——行为漂移变体：
    扫描上界少一（off-by-one），夹具里「关键词压在正文最末一位」的写法它抓不到。
    定性＝设备实现与铭牌 spec 不符（spec：机械字面匹配＝全部字面出现）。"""
    t = inputs["Text"].data
    kw = inputs["关键词"].data
    text, hits = t["text"], []
    for start in range(len(text) - len(kw)):     # 漂移点：正确上界应 +1
        if text[start:start + len(kw)] == kw:
            hits.append({"file": t["file"], "pos": start})
    return Val("命中列表", hits)


def dev_clock_pair(inputs: dict, ctx: dict) -> Val:
    """clock_pair（效应：nil → 钟读数对）——一次读本地钟与原子钟并归一对齐；记录不重算。
    双源读数的不确定度随值入 unc 槽（ONT-24：效应件读世界，世界带来不确定度）。"""
    if inputs:
        raise DeviceError("clock_pair 无输入口（ONT-08／ONT-12）")
    doc = _read_world(ctx["fixture_rel"])
    if "clock" not in doc:
        raise DeviceError(f"{ctx['fixture_rel']} 无钟可读（缺 clock 节）")
    c = doc["clock"]
    return Val("钟读数对", {
        "本地钟读数": c["local"], "原子钟读数": c["atomic"], "对齐偏差": c["offset"],
    }, unc={"本地钟读数": c["local_unc"], "原子钟读数": c["atomic_unc"]})


def dev_diff_time(inputs: dict, ctx: dict) -> Val:
    """diff_time（计算件：(读数一, 读数二) → 偏差量）——纯减法，不做任何校准动作；
    出口不确定度＝进口包络（ONT-24 最小选择：不缩小、不加码）。"""
    return Val("偏差量", abs(inputs["读数一"].data - inputs["读数二"].data),
               inherit_unc(inputs))


def dev_threshold_gate(inputs: dict, ctx: dict) -> Val:
    """threshold_gate（计算件：(数值, 阈值) → 判定）——纯比较，不碰被测的东西；
    判值口径同证据三值常量（EVI-01；本门纯比较，只出 pass／fail）；
    出口不确定度＝进口包络（判定随被测值携带的不确定度保守传播，ONT-24）。"""
    return Val("判定", "pass" if inputs["数值"].data < inputs["阈值"].data else "fail",
               inherit_unc(inputs))


REGISTRY: dict[str, object] = {
    "open_file": dev_open_file, "read_bytes": dev_read_bytes,
    "normalize_text": dev_normalize_text, "search_keyword": dev_search_keyword,
    "clock_pair": dev_clock_pair, "diff_time": dev_diff_time,
    "threshold_gate": dev_threshold_gate,
}
DRIFT_VARIANTS: dict[str, object] = {"search_keyword": dev_search_keyword_drift}


def build_registry(overrides: dict | None = None) -> dict:
    """按铭牌装配设备登记（overrides 只许来自 DRIFT_VARIANTS——回炉演练注入步）。"""
    reg = dict(REGISTRY)
    for k, v in (overrides or {}).items():
        if k not in DRIFT_VARIANTS or v is not DRIFT_VARIANTS[k]:
            raise DeviceError(f"未登记的变体注入：{k}（只许 DRIFT_VARIANTS 内件）")
        reg[k] = v
    return reg


# ==========================================================================
# 四、自证（attest）：给定夹具输入断言输出＝铭牌 spec 所言
# ==========================================================================
def _cards(fixtures: dict) -> list[tuple[str, dict]]:
    return sorted((n, fx["doc"]) for n, fx in fixtures.items() if fx["kind"] == "card")


def _attest_open_file(fixtures, run) -> list[tuple[str, bool, str]]:
    out = []
    name, _doc = _cards(fixtures)[0]
    fx = fixtures[name]
    ctx = {"fixture_rel": fx["rel"], "fixture_name": name}
    before = fx["path"].read_bytes()
    v = run({}, ctx)
    out.append(("在场夹具打开成文件源（path／name 齐）",
                v.type == "文件源" and v.data["name"] == name and v.data["path"] == fx["rel"],
                f"得 {v.data}"))
    out.append(("不开写（打开前后文件字节不变）",
                fx["path"].read_bytes() == before, ""))
    try:
        run({}, {"fixture_rel": "py/ironbird/fixtures/no-such.toml",
                 "fixture_name": "no-such"})
        bad = False
    except DeviceError:
        bad = True
    out.append(("拿不到文件报错不猜（不存在路径必抛）", bad, ""))
    return out


def _attest_read_bytes(fixtures, run) -> list[tuple[str, bool, str]]:
    bad = []
    for name, doc in _cards(fixtures):
        want = doc["card"]["raw"].encode("utf-8")
        src = {"文件源": Val("文件源", {"path": f"py/ironbird/fixtures/{name}.toml",
                                       "name": name})}
        v = run(dict(src), {})
        v2 = run(dict(src), {})
        if not (isinstance(v.data["raw"], bytes) and v.data["raw"] == want
                and canon_val(v) == canon_val(v2)):
            bad.append(name)
    return [("逐段读＝整读（不解码不改内容）且重读一致（三卡）", not bad, "、".join(bad))]


def _attest_normalize_text(fixtures, run) -> list[tuple[str, bool, str]]:
    bad = []
    for name, doc in _cards(fixtures):
        raw = doc["card"]["raw"].encode("utf-8")
        v = run({"Bytes": Val("Bytes", {"file": name, "raw": raw})}, {})
        t = v.data["text"]
        ok = (t == t.lower()                                  # 小写化
              and "  " not in t and "\n" not in t and "\u3000" not in t
              and t == t.strip()                              # 去多空白
              and t == doc["expect"]["normalized"])           # 与夹具记录一致
        again = run({"Bytes": Val("Bytes", {"file": name,
                                            "raw": t.encode("utf-8")})}, {})
        ok = ok and again.data["text"] == t                   # 幂等（ONT-20）
        if not ok:
            bad.append(name)
    return [("小写化＋去多空白＋幂等 f∘f＝f（ONT-20；三卡对夹具记录）", not bad, "、".join(bad))]


def _attest_search_keyword(fixtures, run) -> list[tuple[str, bool, str]]:
    """自证吃注册表里那台（漂移变体注册进来，完整性必红——回炉演练的第二路抓捕）。"""
    out, ok_lit, ok_full, ok_order, bad = [], True, True, True, []
    for name, doc in _cards(fixtures):
        t = doc["expect"]["normalized"]
        v = run({"Text": Val("Text", {"file": name, "text": t}),
                 "关键词": Val("关键词", "铁鸟")}, {})
        hits = v.data
        lit = all(t[h["pos"]:h["pos"] + 2] == "铁鸟" for h in hits)
        full = len(hits) == t.count("铁鸟")
        pos = [h["pos"] for h in hits]
        order = (pos == sorted(pos) and all(b - a >= 2 for a, b in zip(pos, pos[1:]))
                 and all(h["file"] == name for h in hits))
        ok_lit, ok_full, ok_order = ok_lit and lit, ok_full and full, ok_order and order
        if not (lit and full and order):
            bad.append(name)
    out.append(("字面性：逐位切片回验＝关键词", ok_lit, "、".join(bad)))
    out.append(("完整性：命中数＝count（全部字面出现）", ok_full, "、".join(bad)))
    out.append(("机械性：升序、不重叠、带文件与位置", ok_order, "、".join(bad)))
    return out


def _attest_clock_pair(fixtures, run) -> list[tuple[str, bool, str]]:
    fx = next(fx for fx in fixtures.values() if fx["kind"] == "clock")
    c = fx["doc"]["clock"]
    v = run({}, {"fixture_rel": fx["rel"], "fixture_name": fx["name"]})
    d = v.data
    return [
        ("记录不重算：读数与夹具记录逐字相等",
         d["本地钟读数"] == c["local"] and d["原子钟读数"] == c["atomic"]
         and d["对齐偏差"] == c["offset"], ""),
        ("归一对齐：对齐偏差＝本地−原子",
         d["对齐偏差"] == d["本地钟读数"] - d["原子钟读数"], ""),
        ("不确定度随值入 unc 槽（双源各带，ONT-24）",
         v.unc == {"本地钟读数": c["local_unc"], "原子钟读数": c["atomic_unc"]}, ""),
    ]


def _attest_diff_time(_fixtures, run) -> list[tuple[str, bool, str]]:
    v = run({"读数一": Val("钟读数", 1042.75), "读数二": Val("钟读数", 1000.0)}, {})
    v2 = run({"读数一": Val("钟读数", 1000.0), "读数二": Val("钟读数", 1042.75)}, {})
    v3 = run({"读数一": Val("钟读数", 42.0), "读数二": Val("钟读数", 42.0)}, {})
    u = run({"读数一": Val("钟读数", 1042.75, unc=0.05),
             "读数二": Val("钟读数", 1000.0, unc=0.001)}, {})          # 夹具钟的双源口径
    return [("纯减法：|a−b|，交换律成立，自身差为零",
             v.data == 42.75 and v2.data == 42.75 and v3.data == 0, ""),
            ("不确定度传播（ONT-24）：出口包络＝进口包络 max(0.05, 0.001)＝0.05，不缩小",
             u.unc == 0.05 and unc_envelope(u.unc) >= 0.05, f"unc={u.unc}")]


def _attest_threshold_gate(_fixtures, run) -> list[tuple[str, bool, str]]:
    g = run({"数值": Val("偏差量", 42.75), "阈值": Val("数值", 60.0)}, {})
    eq = run({"数值": Val("偏差量", 60.0), "阈值": Val("数值", 60.0)}, {})
    gt = run({"数值": Val("偏差量", 60.1), "阈值": Val("数值", 60.0)}, {})
    u = run({"数值": Val("偏差量", 42.75, unc=0.05), "阈值": Val("数值", 60.0)}, {})
    return [("纯比较：小于过、等于不过、大于不过（age<阈值严格）",
             g.data == "pass" and eq.data == "fail" and gt.data == "fail", ""),
            ("判值口径同证据三值常量（EVI-01：只出三值之一）",
             g.data in ("pass", "fail", "unknown"), ""),
            ("判定随流携带不确定度（ONT-24）：出口包络＝被测值包络 0.05，参数零不确定度",
             u.unc == 0.05 and unc_envelope(u.unc) >= 0.05, f"unc={u.unc}")]


def attest_registry(plates: dict, all_plates: dict) -> list[tuple[str, bool, str]]:
    """登记门自证：七件在场三格齐（NPL-01）；全册同口同规格零重复（NPL-02 判重口径）。"""
    missing = [i for i, p in plates.items()
               if not str(p.get("sig", "")).strip() or not str(p.get("spec", "")).strip()
               or not str(p.get("prov", "")).strip()]
    pairs = [(p.get("sig"), p.get("spec")) for p in all_plates.values()]
    dup = len(pairs) != len(set(pairs))
    return [("七件铭牌在场且三格齐（NPL-01）", not missing, f"缺格 {'、'.join(missing)}"),
            ("全册同口同规格零重复（NPL-02 判重口径最小执行面）", not dup, "")]


def attest_all(registry: dict, fixtures: dict) -> list[tuple[str, bool, str]]:
    """全族自证：登记门＋七件各证铭牌 spec＋纯件两跑同输出（THM-04 最小口径候正式定义）。"""
    plates = load_plates()
    all_plates = tomllib.loads(PLATES_PATH.read_text(encoding="utf-8")).get("plate", [])
    all_plates = {p["id"]: p for p in all_plates}
    out = [(f"登记门·{n}", ok, d) for n, ok, d in attest_registry(plates, all_plates)]
    per = {"open_file": _attest_open_file, "read_bytes": _attest_read_bytes,
           "normalize_text": _attest_normalize_text, "search_keyword": _attest_search_keyword,
           "clock_pair": _attest_clock_pair, "diff_time": _attest_diff_time,
           "threshold_gate": _attest_threshold_gate}
    for dev_id, fn in per.items():
        rows = fn(fixtures, registry[dev_id])   # 自证吃注册表里那台（漂移件注册进来即红）
        for n, ok, d in rows:
            out.append((f"{dev_id}·{n}", ok, d))
    # 纯件两跑同输出（THM-04 传播律的最小执行面；pure 正式定义候办）
    pure_ok, pure_bad = True, []
    for dev_id, sample in [("normalize_text", {"Bytes": Val("Bytes", {"file": "card-a", "raw": "X  Y\nZ".encode()})}),
                           ("diff_time", {"读数一": Val("钟读数", 3.5), "读数二": Val("钟读数", 1.0)}),
                           ("threshold_gate", {"数值": Val("偏差量", 1.0), "阈值": Val("数值", 2.0)})]:
        a, b = registry[dev_id](sample, {}), registry[dev_id](sample, {})
        if canon_val(a) != canon_val(b):
            pure_ok, _ = False, pure_bad.append(dev_id)
    sk = registry["search_keyword"]
    sk_in = {"Text": Val("Text", {"file": "card-a", "text": "铁鸟 铁鸟"}), "关键词": Val("关键词", "铁鸟")}
    if canon_val(sk(sk_in, {})) != canon_val(sk(sk_in, {})):
        pure_ok, _ = False, pure_bad.append("search_keyword")
    out.append(("纯件同输入两跑输出逐字同（THM-04 最小口径，pure 定义候办）",
                pure_ok, "、".join(pure_bad)))
    return out
