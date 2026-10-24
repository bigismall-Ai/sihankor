//! 铁鸟设备族（Rust 真机侧）——七件照铭牌交付（core/law/device-plates.toml，
//! RUL iron-bird-laws §三），行为与 py/ironbird/devices.py 逐字节同口径：
//! - ONT-01／ONT-02：口名从铭牌 sig 机械读出（[`parse_plate_sig`]），七件零互相调用；
//! - ONT-08／ONT-12：open_file／read_bytes／clock_pair 效应件按地面联试口径读夹具世界
//!   （记录不重算，原始值连同不确定度一并入值；非真 IO，限度同 RUL iron-bird-env §五）；
//! - ONT-20：normalize_text 归一再归一不变（件内自检红）；
//! - EVI-01：threshold_gate 判值口径同证据三值常量（本门只出 pass／fail）；
//! - 值的规范文本（canon_val）与进出口哈希（hash_val／hash_inputs）复刻 Python 同名函数。
//! 零私设规则：口型与阈值全部来自铭牌／装配册／夹具数据件，本件不存第二份。

use std::collections::BTreeMap;
use std::path::Path;

use crate::boundary::toml_in;
use crate::canon::{b64_encode, canonical_json, JVal};
use crate::data::TVal;
use crate::ledger::sha16;
use crate::{CoreError, CoreResult};

/// read_bytes 逐段读的段宽（机械常数，同 py/ironbird/devices.py 的 CHUNK）。
const CHUNK: usize = 16;

/// 铁鸟铭牌的出处裁定（七件按此过滤铭牌册）。
const IRONBIRD_RULING: &str = "iron-bird-laws";

// ==========================================================================
// 一、值：带口型的匣子（口型＝plans.toml 装配声明的型；canon 供哈希链入账）
// ==========================================================================
/// 设备值：口型＋载荷＋不确定度（unc 随流传播——ONT-24；RUL preflight-screws §一）。
/// unc 的形（闭集）：None＝零不确定度；Float＝单值；Map(字段名→Float)＝多字段各自。
#[derive(Debug, Clone)]
pub struct Val {
    pub vtype: String,
    pub data: VData,
    pub unc: Option<VData>,
}

/// 值载荷（自有类型；Bytes 是效应件读到的原始字节）。
#[derive(Debug, Clone, PartialEq)]
pub enum VData {
    Str(String),
    Int(i64),
    Float(f64),
    Bool(bool),
    Bytes(Vec<u8>),
    List(Vec<VData>),
    Map(Vec<(String, VData)>),
}

impl VData {
    /// Map 取键（Python `d[key]`／`.get(key)` 口径；非 Map 返回 None）。
    pub fn map_get(&self, key: &str) -> Option<&VData> {
        match self {
            VData::Map(rows) => rows.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }

    pub fn as_str(&self) -> Option<&str> {
        match self {
            VData::Str(s) => Some(s),
            _ => None,
        }
    }

    pub fn as_f64(&self) -> Option<f64> {
        match self {
            VData::Float(f) => Some(*f),
            _ => None,
        }
    }

    pub fn as_i64(&self) -> Option<i64> {
        match self {
            VData::Int(i) => Some(*i),
            _ => None,
        }
    }

    /// Python 真值口径（evaluate_accepts 的 nonempty 判用）：
    /// 空串／空表／空列表／空字节／0／0.0／false 皆假。
    pub fn py_truthy(&self) -> bool {
        match self {
            VData::Str(s) => !s.is_empty(),
            VData::Int(i) => *i != 0,
            VData::Float(f) => *f != 0.0,
            VData::Bool(b) => *b,
            VData::Bytes(b) => !b.is_empty(),
            VData::List(l) => !l.is_empty(),
            VData::Map(m) => !m.is_empty(),
        }
    }

    /// Python `==` 口径与 TOML 值比（evaluate_accepts 的 equals 判用；int==float 数值等）。
    pub fn py_eq_tval(&self, other: &TVal) -> bool {
        match (self, other) {
            (VData::Str(a), TVal::Str(b)) => a == b,
            (VData::Int(a), TVal::Int(b)) => a == b,
            (VData::Int(a), TVal::Float(b)) => *a as f64 == *b && (*b).fract() == 0.0,
            (VData::Float(a), TVal::Int(b)) => *a == *b as f64 && a.fract() == 0.0,
            (VData::Float(a), TVal::Float(b)) => a == b,
            (VData::Bool(a), TVal::Bool(b)) => a == b,
            _ => false,
        }
    }

    /// 载荷转规范 JSON 值（bytes → "b64:…"，Python `_canon_data` 同式）。
    pub fn to_jval(&self) -> JVal {
        match self {
            VData::Str(s) => JVal::Str(s.clone()),
            VData::Int(i) => JVal::Int(*i),
            VData::Float(f) => JVal::Float(*f),
            VData::Bool(b) => JVal::Bool(*b),
            VData::Bytes(b) => JVal::Str(format!("b64:{}", b64_encode(b))),
            VData::List(items) => JVal::Arr(items.iter().map(|v| v.to_jval()).collect()),
            VData::Map(rows) => {
                JVal::Obj(rows.iter().map(|(k, v)| (k.clone(), v.to_jval())).collect())
            }
        }
    }
}

/// TVal → VData（参数值与夹具记录值进设备的口径；无 Bytes 形，铁鸟数据域不涉）。
pub fn vdata_from_tval(t: &TVal) -> CoreResult<VData> {
    Ok(match t {
        TVal::Str(s) => VData::Str(s.clone()),
        TVal::Int(i) => VData::Int(*i),
        TVal::Float(f) => VData::Float(*f),
        TVal::Bool(b) => VData::Bool(*b),
        TVal::Arr(items) => {
            VData::List(items.iter().map(vdata_from_tval).collect::<CoreResult<Vec<_>>>()?)
        }
        TVal::Table(rows) => VData::Map(
            rows.iter()
                .map(|(k, v)| Ok((k.clone(), vdata_from_tval(v)?)))
                .collect::<CoreResult<Vec<_>>>()?,
        ),
    })
}

/// 值的规范文本：`{"data": …, "type": …, "unc": …}`，键序确定（sort_keys）——
/// Python `devices.canon_val` 逐字节同串；unc 恒占一键（None 记 null），
/// 不确定度随值入哈希面，ONT-24 的执法对表才闭得住。
pub fn canon_val(v: &Val) -> CoreResult<String> {
    canonical_json(&JVal::Obj(vec![
        ("type".into(), JVal::s(&v.vtype)),
        ("data".into(), v.data.to_jval()),
        (
            "unc".into(),
            match &v.unc {
                None => JVal::Null,
                Some(u) => u.to_jval(),
            },
        ),
    ]))
}

/// 值哈希（Python `devices.hash_val` 同式）。
pub fn hash_val(v: &Val) -> CoreResult<String> {
    Ok(sha16(&canon_val(v)?))
}

/// ONT-22 的 hash(consumed(d))：整把输入（槽名→值的规范文本）压一条——
/// Python `devices.hash_inputs` 同式（值是 canon_val 的串，不是裸值）。
pub fn hash_inputs(ins: &Inputs) -> CoreResult<String> {
    let obj = JVal::Obj(
        ins.iter()
            .map(|(slot, val)| Ok((slot.clone(), JVal::Str(canon_val(val)?))))
            .collect::<CoreResult<Vec<_>>>()?,
    );
    Ok(sha16(&canonical_json(&obj)?))
}

// ==========================================================================
// 一之二、不确定度传播口径（ONT-24 执法面；RUL preflight-screws §一）——
// 只立「不缩小」（包络比较），不立传播公式：设备侧出口取进口包络＝满足律的最小选择，
// RSS 等真实传播公式候真实不确定度数据再修法。Python devices.unc_envelope 等同式。
// ==========================================================================
/// 不确定度的包络（元语言数值，可比大小）：None→0；Float→自身；Map→逐键最大。
pub fn unc_envelope(unc: &Option<VData>) -> f64 {
    match unc {
        None => 0.0,
        Some(VData::Float(f)) => *f,
        Some(VData::Map(rows)) => rows
            .iter()
            .filter_map(|(_, v)| v.as_f64())
            .fold(0.0f64, f64::max),
        _ => 0.0,
    }
}

/// unc(consumed(d)) 的包络：整把输入逐值取最大（空输入＝0，效应件天然过）。
pub fn inputs_unc_max(ins: &Inputs) -> f64 {
    ins.iter()
        .map(|(_, v)| unc_envelope(&v.unc))
        .fold(0.0f64, f64::max)
}

/// 从多字段值的不确定度里切出单字段那份（Map 才有；None/Float 切不出＝None）。
pub fn field_unc(parent_unc: &Option<VData>, field: &str) -> Option<VData> {
    match parent_unc {
        Some(VData::Map(rows)) => rows
            .iter()
            .find(|(k, _)| k == field)
            .and_then(|(_, v)| v.as_f64())
            .map(VData::Float),
        _ => None,
    }
}

/// 非效应件出口不确定度＝进口包络（ONT-24 最小选择：不缩小、不加码）；
/// 包络为零记 None（零不确定度起步）。Python `inherit_unc` 同式。
pub fn inherit_unc(ins: &Inputs) -> Option<VData> {
    let env = inputs_unc_max(ins);
    if env == 0.0 {
        None
    } else {
        Some(VData::Float(env))
    }
}

/// 夹具期望面读法（expect:* 闭集）：纯件定值——预测侧住 Python 法源侧，
/// 本函数只服务独立复算件（crate::evidence，EVI 执法面），与 Python
/// `devices.expect_face_value` 同式（两侧都独立于实测面，一处口径防漂移）。
pub fn expect_face_value(src: &str, doc: &TVal, fixture_name: &str) -> CoreResult<Val> {
    if !src.starts_with("expect:") {
        return Err(CoreError::new(format!("期望面口径 {src:?} 不以 expect: 开头")));
    }
    let expect = doc
        .get("expect")
        .ok_or_else(|| CoreError::new("夹具缺期望面（expect 节）"))?;
    match src {
        "expect:normalized" => Ok(Val {
            vtype: "Text".into(),
            data: VData::Map(vec![
                ("file".into(), VData::Str(fixture_name.into())),
                (
                    "text".into(),
                    VData::Str(
                        expect
                            .get("normalized")
                            .and_then(|v| v.as_str())
                            .ok_or_else(|| CoreError::new("expect.normalized 缺"))?
                            .to_string(),
                    ),
                ),
            ]),
            unc: None,
        }),
        "expect:age" => Ok(Val {
            vtype: "偏差量".into(),
            data: VData::Float(
                expect
                    .get("age")
                    .and_then(|v| v.as_f64())
                    .ok_or_else(|| CoreError::new("expect.age 缺"))?,
            ),
            unc: None,
        }),
        "expect:verdict" => Ok(Val {
            vtype: "判定".into(),
            data: VData::Str(
                expect
                    .get("verdict")
                    .and_then(|v| v.as_str())
                    .ok_or_else(|| CoreError::new("expect.verdict 缺"))?
                    .to_string(),
            ),
            unc: None,
        }),
        "expect:hits" => {
            let hits = expect
                .get("hits")
                .and_then(|v| v.as_arr())
                .ok_or_else(|| CoreError::new("expect.hits 缺"))?;
            let mut rows = Vec::new();
            for h in hits {
                rows.push(VData::Map(vec![
                    (
                        "file".into(),
                        VData::Str(
                            h.get("file")
                                .and_then(|v| v.as_str())
                                .ok_or_else(|| CoreError::new("expect.hits 行缺 file"))?
                                .to_string(),
                        ),
                    ),
                    (
                        "pos".into(),
                        VData::Int(
                            h.get("pos")
                                .and_then(|v| v.as_i64())
                                .ok_or_else(|| CoreError::new("expect.hits 行缺 pos"))?,
                        ),
                    ),
                ]));
            }
            Ok(Val { vtype: "命中列表".into(), data: VData::List(rows), unc: None })
        }
        _ => Err(CoreError::new(format!(
            "期望面口径 {src:?} 不在闭集（expect:normalized/hits/age/verdict）"
        ))),
    }
}

// ==========================================================================
// 二、铭牌读法：机械切 sig 的口（NPL-01 的口格；Python parse_plate_sig 同式）
// ==========================================================================
/// 铭牌 sig 切出的口：入口槽名序列、是否效应件（ins==[nil]）、出口。
#[derive(Debug, Clone)]
pub struct Sig {
    pub ins: Vec<String>,
    pub effect: bool,
    pub out: SigOut,
}

/// 出口：单名或元组多名（Python 里 out 是 str 或 list 的二形）。
#[derive(Debug, Clone)]
pub enum SigOut {
    One(String),
    Many(Vec<String>),
}

fn slots(part: &str) -> Vec<String> {
    let part = part.trim();
    if part.starts_with('(') && part.ends_with(')') {
        part[1..part.len() - 1]
            .split(',')
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
            .collect()
    } else if part.is_empty() {
        Vec::new()
    } else {
        vec![part.to_string()]
    }
}

/// 机械切铭牌 sig 的口（复刻 Python `parse_plate_sig`：`口：(.+?)（` 非贪心到全角括号）。
pub fn parse_plate_sig(sig: &str) -> CoreResult<Sig> {
    let marker = "口：";
    let start = sig
        .find(marker)
        .ok_or_else(|| CoreError::new(format!("铭牌 sig 读不出口：{sig:?}")))?;
    let rest = &sig[start + marker.len()..];
    let end = rest
        .find('（')
        .ok_or_else(|| CoreError::new(format!("铭牌 sig 读不出口：{sig:?}")))?;
    let segment = rest[..end].trim();
    let (left, right) = segment
        .split_once('→')
        .ok_or_else(|| CoreError::new(format!("铭牌 sig 无 → 分向：{sig:?}")))?;
    let ins = slots(left);
    let effect = ins.len() == 1 && ins[0] == "nil";
    let ins = if effect { Vec::new() } else { ins };
    let rs = slots(right);
    let out = if rs.len() > 1 {
        SigOut::Many(rs)
    } else if let Some(one) = rs.into_iter().next() {
        SigOut::One(one)
    } else {
        SigOut::One(right.trim().to_string())
    };
    Ok(Sig { ins, effect, out })
}

/// 铭牌（NPL-01 三格＋出处裁定）。
#[derive(Debug, Clone)]
pub struct Plate {
    pub id: String,
    pub sig: String,
    pub spec: String,
    pub prov: String,
    pub ruling: String,
}

/// 读铭牌册（core/law/device-plates.toml），按出处裁铁鸟七件——
/// 数据复用法源侧同一份文件，不在 Rust 里复制口型。
pub fn load_plates(root: &Path) -> CoreResult<BTreeMap<String, Plate>> {
    let path = root.join("core/law/device-plates.toml");
    let text = std::fs::read_to_string(&path)
        .map_err(|e| CoreError::new(format!("读不到铭牌册 {path:?}：{e}")))?;
    let doc = toml_in::parse_toml(&text)?;
    let mut out = BTreeMap::new();
    for row in doc
        .get("plate")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| CoreError::new("铭牌册无 plate 数组"))?
    {
        let get_str = |k: &str| -> CoreResult<String> {
            row.get(k)
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
                .ok_or_else(|| CoreError::new(format!("铭牌行缺 {k}")))
        };
        let ruling = get_str("ruling")?;
        if ruling != IRONBIRD_RULING {
            continue; // 只裁铁鸟七件（Python load_plates 同滤）
        }
        let plate = Plate {
            id: get_str("id")?,
            sig: get_str("sig")?,
            spec: get_str("spec")?,
            prov: get_str("prov")?,
            ruling,
        };
        out.insert(plate.id.clone(), plate);
    }
    Ok(out)
}

// ==========================================================================
// 三、执行上下文与输入（效应件读夹具世界：记录不重算）
// ==========================================================================
/// 夹具世界（rel 路径 → 解析好的夹具文档）——效应件的「地面世界」。
pub type WorldDocs = BTreeMap<String, TVal>;

/// 设备输入：槽名→值（保 bind 序；取值按槽名）。
#[derive(Debug, Default)]
pub struct Inputs(Vec<(String, Val)>);

impl Inputs {
    pub fn new() -> Self {
        Inputs(Vec::new())
    }

    pub fn push(&mut self, slot: &str, val: Val) {
        self.0.push((slot.to_string(), val));
    }

    pub fn get(&self, slot: &str) -> Option<&Val> {
        self.0.iter().find(|(k, _)| k == slot).map(|(_, v)| v)
    }

    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }

    pub fn iter(&self) -> impl Iterator<Item = &(String, Val)> {
        self.0.iter()
    }
}

/// 执行上下文（Python 侧 ctx＝task：夹具指针＋世界面）。
pub struct Ctx<'a> {
    pub fixture_rel: &'a str,
    pub fixture_name: &'a str,
    pub world: &'a WorldDocs,
}

impl Ctx<'_> {
    /// 效应件读夹具世界（拿不到即报错不猜——铭牌 spec）。
    fn world_doc(&self, rel: &str) -> CoreResult<&TVal> {
        self.world
            .get(rel)
            .ok_or_else(|| CoreError::new(format!("拿不到文件：{rel}（铭牌 spec：报错不猜）")))
    }
}

// ==========================================================================
// 四、七件设备：run(inputs, ctx) -> Val（口对不对由网关 ONT-04 执，件内不猜）
// ==========================================================================
fn dev_open_file(ins: &Inputs, ctx: &Ctx) -> CoreResult<Val> {
    // open_file（效应：nil → Raw 的具体形＝文件源）——按路径把文件打开成可读字节源。
    if !ins.is_empty() {
        return Err(CoreError::new("open_file 无输入口（ONT-08／ONT-12）"));
    }
    let doc = ctx.world_doc(ctx.fixture_rel)?;
    if !doc.has("card") && !doc.has("clock") {
        return Err(CoreError::new(format!(
            "{} 不是可读世界件（无 card／clock 节）",
            ctx.fixture_rel
        )));
    }
    Ok(Val {
        vtype: "文件源".into(),
        data: VData::Map(vec![
            ("path".into(), VData::Str(ctx.fixture_rel.into())),
            ("name".into(), VData::Str(ctx.fixture_name.into())),
        ]),
        unc: None,
    })
}

fn dev_read_bytes(ins: &Inputs, ctx: &Ctx) -> CoreResult<Val> {
    // read_bytes（效应：文件源 → Bytes）——逐段读原始字节，不解码不改内容。
    let src = ins
        .get("文件源")
        .ok_or_else(|| CoreError::new("read_bytes 缺「文件源」口（铭牌 sig）"))?;
    let path = src
        .data
        .map_get("path")
        .and_then(|v| v.as_str())
        .ok_or_else(|| CoreError::new("文件源缺 path"))?;
    let doc = ctx.world_doc(path)?;
    let card = doc
        .get("card")
        .ok_or_else(|| CoreError::new(format!("{path} 无正文可读（缺 card.raw）")))?;
    let raw = card
        .get("raw")
        .and_then(|v| v.as_str())
        .ok_or_else(|| CoreError::new(format!("{path} 无正文可读（缺 card.raw）")))?;
    let data = raw.as_bytes().to_vec();
    let mut out = Vec::with_capacity(data.len());
    for chunk in data.chunks(CHUNK) {
        out.extend_from_slice(chunk); // 逐段读（段宽 16，机械常数）
    }
    if out != data {
        return Err(CoreError::new("分段拼回与整读不一致（不改内容之自检红）"));
    }
    let name = src
        .data
        .map_get("name")
        .and_then(|v| v.as_str())
        .ok_or_else(|| CoreError::new("文件源缺 name"))?;
    Ok(Val {
        vtype: "Bytes".into(),
        data: VData::Map(vec![
            ("file".into(), VData::Str(name.to_string())),
            ("raw".into(), VData::Bytes(out)),
        ]),
        unc: inherit_unc(ins),
    })
}

/// Python `re \s`（str 型）全集＝str.strip() 全集——与 Rust std `is_whitespace` 不同
/// （后者不含 U+001C–001F）；逐点照 Python 列，不复用 std 判断。
fn is_py_ws(c: char) -> bool {
    matches!(
        c,
        '\t' | '\n'
            | '\u{0b}'
            | '\u{0c}'
            | '\r'
            | '\u{1c}'
            | '\u{1d}'
            | '\u{1e}'
            | '\u{1f}'
            | ' '
            | '\u{85}'
            | '\u{a0}'
            | '\u{1680}'
            | '\u{2028}'
            | '\u{2029}'
            | '\u{202f}'
            | '\u{205f}'
            | '\u{3000}'
    ) || ('\u{2000}'..='\u{200a}').contains(&c)
}

/// 小写化＋多空白归一（Python `_normalize` 同式：lower → \s+ 压一空格 → strip）。
fn normalize(text: &str) -> String {
    let lowered = text.to_lowercase(); // Python str.lower()：Unicode 小写化
    let mut collapsed = String::with_capacity(lowered.len());
    let mut in_ws = false;
    for c in lowered.chars() {
        if is_py_ws(c) {
            if !in_ws {
                collapsed.push(' ');
                in_ws = true;
            }
        } else {
            collapsed.push(c);
            in_ws = false;
        }
    }
    collapsed.trim_matches(|c: char| is_py_ws(c)).to_string()
}

fn dev_normalize_text(ins: &Inputs, _ctx: &Ctx) -> CoreResult<Val> {
    // normalize_text（归一件：Bytes → Text）——解码与空白归一，归一再归一不变（ONT-20）。
    let b = ins
        .get("Bytes")
        .ok_or_else(|| CoreError::new("normalize_text 缺「Bytes」口（铭牌 sig）"))?;
    let raw = b
        .data
        .map_get("raw")
        .ok_or_else(|| CoreError::new("Bytes 缺 raw"))?;
    let bytes = match raw {
        VData::Bytes(bs) => bs,
        _ => return Err(CoreError::new("Bytes 的 raw 不是字节（口型不对，件内不猜）")),
    };
    let text = std::str::from_utf8(bytes)
        .map_err(|_| CoreError::new("Bytes 解码失败（铭牌 spec：解码与空白归一）"))?;
    let norm = normalize(text);
    if normalize(&norm) != norm {
        return Err(CoreError::new("归一不幂等（ONT-20）"));
    }
    let file = b
        .data
        .map_get("file")
        .and_then(|v| v.as_str())
        .ok_or_else(|| CoreError::new("Bytes 缺 file"))?;
    Ok(Val {
        vtype: "Text".into(),
        data: VData::Map(vec![
            ("file".into(), VData::Str(file.to_string())),
            ("text".into(), VData::Str(norm)),
        ]),
        unc: inherit_unc(ins),
    })
}

fn dev_search_keyword(ins: &Inputs, _ctx: &Ctx) -> CoreResult<Val> {
    // search_keyword（计算件：(Text, 关键词) → 命中列表）——机械字面匹配，
    // 左到右、不重叠、全区间；位置按码点计数（Python str.find 的索引口径）。
    let t = ins
        .get("Text")
        .ok_or_else(|| CoreError::new("search_keyword 缺「Text」口（铭牌 sig）"))?;
    let kw = ins
        .get("关键词")
        .ok_or_else(|| CoreError::new("search_keyword 缺「关键词」口（铭牌 sig）"))?;
    let text = t
        .data
        .map_get("text")
        .and_then(|v| v.as_str())
        .ok_or_else(|| CoreError::new("Text 缺 text"))?;
    let file = t
        .data
        .map_get("file")
        .and_then(|v| v.as_str())
        .ok_or_else(|| CoreError::new("Text 缺 file"))?;
    let keyword = kw
        .data
        .as_str()
        .ok_or_else(|| CoreError::new("关键词不是字符串（口型不对，件内不猜）"))?;
    if keyword.is_empty() {
        return Err(CoreError::new("关键词为空（Python 同口径会失控；铁鸟数据域不涉，报错不猜）"));
    }
    let tc: Vec<char> = text.chars().collect();
    let kc: Vec<char> = keyword.chars().collect();
    let mut hits = Vec::new();
    let mut i = 0usize;
    while i + kc.len() <= tc.len() {
        if tc[i..i + kc.len()] == kc[..] {
            hits.push(VData::Map(vec![
                ("file".into(), VData::Str(file.to_string())),
                ("pos".into(), VData::Int(i as i64)),
            ]));
            i += kc.len(); // 不重叠：跳过一个关键词宽
        } else {
            i += 1;
        }
    }
    Ok(Val { vtype: "命中列表".into(), data: VData::List(hits), unc: inherit_unc(ins) })
}

fn dev_clock_pair(ins: &Inputs, ctx: &Ctx) -> CoreResult<Val> {
    // clock_pair（效应：nil → 钟读数对）——一次读本地钟与原子钟并归一对齐；记录不重算。
    if !ins.is_empty() {
        return Err(CoreError::new("clock_pair 无输入口（ONT-08／ONT-12）"));
    }
    let doc = ctx.world_doc(ctx.fixture_rel)?;
    let clock = doc
        .get("clock")
        .ok_or_else(|| CoreError::new(format!("{} 无钟可读（缺 clock 节）", ctx.fixture_rel)))?;
    let f = |k: &str| -> CoreResult<f64> {
        clock
            .get(k)
            .and_then(|v| v.as_f64())
            .ok_or_else(|| CoreError::new(format!("clock 缺 {k}（夹具世界面）")))
    };
    let unc_f = |k: &str| -> CoreResult<f64> {
        clock
            .get(k)
            .and_then(|v| v.as_f64())
            .ok_or_else(|| CoreError::new(format!("clock 缺 {k}（夹具世界面）")))
    };
    Ok(Val {
        vtype: "钟读数对".into(),
        data: VData::Map(vec![
            ("本地钟读数".into(), VData::Float(f("local")?)),
            ("原子钟读数".into(), VData::Float(f("atomic")?)),
            ("对齐偏差".into(), VData::Float(f("offset")?)),
        ]),
        // 双源读数的不确定度随值入 unc 槽（ONT-24：效应件读世界，世界带来不确定度）
        unc: Some(VData::Map(vec![
            ("本地钟读数".into(), VData::Float(unc_f("local_unc")?)),
            ("原子钟读数".into(), VData::Float(unc_f("atomic_unc")?)),
        ])),
    })
}

fn dev_diff_time(ins: &Inputs, _ctx: &Ctx) -> CoreResult<Val> {
    // diff_time（计算件：(读数一, 读数二) → 偏差量）——纯减法，不做任何校准动作；
    // 出口不确定度＝进口包络（ONT-24 最小选择：不缩小、不加码）。
    let a = ins
        .get("读数一")
        .and_then(|v| v.data.as_f64())
        .ok_or_else(|| CoreError::new("diff_time 缺「读数一」或非数值（铭牌 sig）"))?;
    let b = ins
        .get("读数二")
        .and_then(|v| v.data.as_f64())
        .ok_or_else(|| CoreError::new("diff_time 缺「读数二」或非数值（铭牌 sig）"))?;
    Ok(Val {
        vtype: "偏差量".into(),
        data: VData::Float((a - b).abs()),
        unc: inherit_unc(ins),
    })
}

fn dev_threshold_gate(ins: &Inputs, _ctx: &Ctx) -> CoreResult<Val> {
    // threshold_gate（计算件：(数值, 阈值) → 判定）——纯比较（age<阈值严格）；
    // 判值口径同证据三值常量（EVI-01；本门只出 pass／fail）；
    // 出口不确定度＝进口包络（判定随被测值携带的不确定度保守传播，ONT-24）。
    let v = ins
        .get("数值")
        .and_then(|x| x.data.as_f64())
        .ok_or_else(|| CoreError::new("threshold_gate 缺「数值」或非数值（铭牌 sig）"))?;
    let t = ins
        .get("阈值")
        .and_then(|x| x.data.as_f64())
        .ok_or_else(|| CoreError::new("threshold_gate 缺「阈值」或非数值（铭牌 sig）"))?;
    Ok(Val {
        vtype: "判定".into(),
        data: VData::Str(if v < t { "pass" } else { "fail" }.into()),
        unc: inherit_unc(ins),
    })
}

/// 设备登记（铁鸟七件；Python REGISTRY 的 Rust 面——漂移变体不入真机，演练住 Python 侧）。
pub fn registry_get(device: &str) -> Option<for<'a, 'b> fn(&'a Inputs, &'b Ctx<'b>) -> CoreResult<Val>> {
    match device {
        "open_file" => Some(dev_open_file),
        "read_bytes" => Some(dev_read_bytes),
        "normalize_text" => Some(dev_normalize_text),
        "search_keyword" => Some(dev_search_keyword),
        "clock_pair" => Some(dev_clock_pair),
        "diff_time" => Some(dev_diff_time),
        "threshold_gate" => Some(dev_threshold_gate),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // 向量出处：python3 实跑 py/ironbird/devices.py（2026-10-24）——hash_val／hash_inputs
    // 的期望值全部来自 Python 侧真产出（与盘上铁鸟账本 generated/ironbird/ledger.ndjson 一致）。

    fn fixture_world() -> WorldDocs {
        let mut w = WorldDocs::new();
        for name in ["card-a.toml", "card-b.toml", "card-c.toml", "clock.toml"] {
            let text = std::fs::read_to_string(
                std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                    .join("../../py/ironbird/fixtures")
                    .join(name),
            )
            .unwrap();
            w.insert(format!("py/ironbird/fixtures/{name}"), toml_in::parse_toml(&text).unwrap());
        }
        w
    }

    #[test]
    fn parse_plate_sig_seven_plates() {
        // 七件铭牌 sig 全切对（对照 Python parse_plate_sig 的产出）
        let cases: Vec<(&str, Vec<&str>, bool, SigOut)> = vec![
            ("口：nil → Raw（效应件：按路径把一个文件打开成可读字节源；照 ONT-08／ONT-12 无输入口）",
             vec![], true, SigOut::One("Raw".into())),
            ("口：文件源 → Bytes（效应件：从字节源读出原始字节）",
             vec!["文件源"], false, SigOut::One("Bytes".into())),
            ("口：Bytes → Text（归一件：原始字节归一成规范文本；照 ONT-20 输出规范且幂等）",
             vec!["Bytes"], false, SigOut::One("Text".into())),
            ("口：(Text, 关键词) → 命中列表（计算件：在文本里找关键词）",
             vec!["Text", "关键词"], false, SigOut::One("命中列表".into())),
            ("口：nil → (本地钟读数, 原子钟读数, 对齐偏差)（效应件：一次读本地钟与原子钟并归一对齐；照 ONT-08／ONT-12 无输入口）",
             vec![], true,
             SigOut::Many(vec!["本地钟读数".into(), "原子钟读数".into(), "对齐偏差".into()])),
            ("口：(读数一, 读数二) → 偏差量（计算件：算两次钟读数的差）",
             vec!["读数一", "读数二"], false, SigOut::One("偏差量".into())),
            ("口：(数值, 阈值) → 判定（计算件：数值过不过阈值，判定口径同证据三值常量）",
             vec!["数值", "阈值"], false, SigOut::One("判定".into())),
        ];
        for (sig, want_ins, effect, want_out) in cases {
            let s = parse_plate_sig(sig).unwrap();
            assert_eq!(s.ins, want_ins, "ins of {sig:?}");
            assert_eq!(s.effect, effect, "effect of {sig:?}");
            assert!(s.out_matches(&want_out), "out of {sig:?}");
        }
    }

    impl Sig {
        fn out_matches(&self, other: &SigOut) -> bool {
            matches!(
                (&self.out, other),
                (SigOut::One(a), SigOut::One(b)) if a == b
            ) || matches!(
                (&self.out, other),
                (SigOut::Many(a), SigOut::Many(b)) if a == b
            )
        }
    }

    #[test]
    fn hash_val_python_vectors() {
        // 向量出处：python3 实跑 py/ironbird/devices.py（2026-10-24，含 unc 槽——
        // None 记 null 恒占一键；期望值全部来自 Python 侧真产出）。
        let vals = vec![
            (Val { vtype: "文件源".into(), data: VData::Map(vec![
                ("path".into(), VData::Str("py/ironbird/fixtures/card-a.toml".into())),
                ("name".into(), VData::Str("card-a".into())),
            ]), unc: None }, "1fa7bfe33b4a693e"),
            (Val { vtype: "Bytes".into(), data: VData::Map(vec![
                ("file".into(), VData::Str("card-b".into())),
                ("raw".into(), VData::Bytes("次卡：多空白与换行。\n\n铁鸟　读夹具　不接真活。\nEND".as_bytes().to_vec())),
            ]), unc: None }, "c73c4a0347c76484"),
            (Val { vtype: "Text".into(), data: VData::Map(vec![
                ("file".into(), VData::Str("card-b".into())),
                ("text".into(), VData::Str("次卡：多空白与换行。 铁鸟 读夹具 不接真活。 end".into())),
            ]), unc: None }, "16e782c526d5db34"),
            (Val { vtype: "命中列表".into(), data: VData::List(vec![
                VData::Map(vec![("file".into(), VData::Str("card-a".into())), ("pos".into(), VData::Int(0))]),
                VData::Map(vec![("file".into(), VData::Str("card-a".into())), ("pos".into(), VData::Int(39))]),
            ]), unc: None }, "755b38692c4fde45"),
            (Val { vtype: "钟读数对".into(), data: VData::Map(vec![
                ("本地钟读数".into(), VData::Float(1042.75)),
                ("原子钟读数".into(), VData::Float(1000.0)),
                ("对齐偏差".into(), VData::Float(42.75)),
            ]), unc: Some(VData::Map(vec![
                ("本地钟读数".into(), VData::Float(0.05)),
                ("原子钟读数".into(), VData::Float(0.001)),
            ])) }, "765cef30f35289f0"),
            // 不确定度随流传播后的纯件出口（ONT-24：diff_time／threshold_gate 出口包络 0.05）
            (Val { vtype: "偏差量".into(), data: VData::Float(42.75), unc: Some(VData::Float(0.05)) },
             "23ed5751c01ec9c0"),
            (Val { vtype: "判定".into(), data: VData::Str("pass".into()), unc: Some(VData::Float(0.05)) },
             "33e006d259012403"),
            (Val { vtype: "关键词".into(), data: VData::Str("铁鸟".into()), unc: None }, "d7c6da63cbf65ef7"),
            (Val { vtype: "数值".into(), data: VData::Float(60.0), unc: None }, "6c12cf50e688aabe"),
        ];
        for (v, want) in vals {
            assert_eq!(hash_val(&v).unwrap(), want, "canon_val of {} / {:?}", v.vtype, canon_val(&v));
        }
    }

    #[test]
    fn hash_inputs_python_vectors() {
        let empty = Inputs::new();
        assert_eq!(hash_inputs(&empty).unwrap(), "44136fa355b3678a"); // sha16("{}")
        // 不确定度随值进哈希面：双源读数各带 unc 后 in_hash 变（Python 实跑向量）
        let mut ins = Inputs::new();
        ins.push("读数一", Val { vtype: "钟读数".into(), data: VData::Float(1042.75),
                                unc: Some(VData::Float(0.05)) });
        ins.push("读数二", Val { vtype: "钟读数".into(), data: VData::Float(1000.0),
                                unc: Some(VData::Float(0.001)) });
        assert_eq!(hash_inputs(&ins).unwrap(), "8eade40a43c4be03");
        let mut ins2 = Inputs::new();
        ins2.push("Text", Val { vtype: "Text".into(), data: VData::Map(vec![
            ("file".into(), VData::Str("card-c".into())),
            ("text".into(), VData::Str("铁鸟演练卡：末尾再压一个——铁鸟".into())),
        ]), unc: None });
        ins2.push("关键词", Val { vtype: "关键词".into(), data: VData::Str("铁鸟".into()), unc: None });
        assert_eq!(hash_inputs(&ins2).unwrap(), "3e62bb362647981a");
    }

    #[test]
    fn unc_envelope_and_inherit() {
        // ONT-24 包络口径：None→0；Float→自身；Map→逐键最大；inherit_unc 零记 None
        assert_eq!(unc_envelope(&None), 0.0);
        assert_eq!(unc_envelope(&Some(VData::Float(0.05))), 0.05);
        assert_eq!(
            unc_envelope(&Some(VData::Map(vec![
                ("本地钟读数".into(), VData::Float(0.05)),
                ("原子钟读数".into(), VData::Float(0.001)),
            ]))),
            0.05
        );
        let mut ins = Inputs::new();
        ins.push("数值", Val { vtype: "偏差量".into(), data: VData::Float(42.75),
                              unc: Some(VData::Float(0.05)) });
        ins.push("阈值", Val { vtype: "数值".into(), data: VData::Float(60.0), unc: None });
        assert_eq!(inherit_unc(&ins), Some(VData::Float(0.05)));   // max(0.05, 0)＝0.05
        assert!(inherit_unc(&Inputs::new()).is_none());             // 零起步记 None
        // 字段切传：从多字段不确定度里切单字段那份
        let parent = Some(VData::Map(vec![
            ("本地钟读数".into(), VData::Float(0.05)),
            ("原子钟读数".into(), VData::Float(0.001)),
        ]));
        assert_eq!(field_unc(&parent, "本地钟读数"), Some(VData::Float(0.05)));
        assert_eq!(field_unc(&parent, "对齐偏差"), None);            // 未声明＝零
        assert_eq!(field_unc(&None, "本地钟读数"), None);
    }

    #[test]
    fn devices_run_against_fixtures() {
        let world = fixture_world();
        let ctx = Ctx { fixture_rel: "py/ironbird/fixtures/card-a.toml", fixture_name: "card-a", world: &world };
        // open_file → read_bytes → normalize_text → search_keyword 全链（对照夹具期望面）
        let f = registry_get("open_file").unwrap()(&Inputs::new(), &ctx).unwrap();
        assert_eq!(hash_val(&f).unwrap(), "1fa7bfe33b4a693e");
        let mut ins = Inputs::new();
        ins.push("文件源", f);
        let b = registry_get("read_bytes").unwrap()(&ins, &ctx).unwrap();
        let mut ins2 = Inputs::new();
        ins2.push("Bytes", b);
        let t = registry_get("normalize_text").unwrap()(&ins2, &ctx).unwrap();
        // 归一结果与夹具期望面逐字相等
        assert_eq!(t.data.map_get("text").and_then(|v| v.as_str()).unwrap(),
                   "铁鸟地面联试。首卡：the ironbird plates keep the 铁鸟 honest.");
        let mut ins3 = Inputs::new();
        ins3.push("Text", t);
        ins3.push("关键词", Val { vtype: "关键词".into(), data: VData::Str("铁鸟".into()), unc: None });
        let hits = registry_get("search_keyword").unwrap()(&ins3, &ctx).unwrap();
        // 位置按码点计数：期望 0 与 39（夹具 card-a 的 expect.hits）
        match &hits.data {
            VData::List(rows) => {
                let pos: Vec<i64> = rows.iter().map(|r| r.map_get("pos").and_then(|v| v.as_i64()).unwrap()).collect();
                assert_eq!(pos, vec![0, 39]);
            }
            _ => panic!("命中列表形不对"),
        }
        // clock_pair → diff_time → threshold_gate 全链（不确定度随流传播，ONT-24）
        let cctx = Ctx { fixture_rel: "py/ironbird/fixtures/clock.toml", fixture_name: "clock", world: &world };
        let c = registry_get("clock_pair").unwrap()(&Inputs::new(), &cctx).unwrap();
        assert_eq!(hash_val(&c).unwrap(), "765cef30f35289f0");
        // 双源不确定度在 unc 槽（本地 0.05／原子 0.001），数据面只有三个读数
        assert_eq!(unc_envelope(&c.unc), 0.05);
        let mut di = Inputs::new();
        di.push("读数一", Val { vtype: "钟读数".into(),
                              data: c.data.map_get("本地钟读数").unwrap().clone(),
                              unc: field_unc(&c.unc, "本地钟读数") });
        di.push("读数二", Val { vtype: "钟读数".into(),
                              data: c.data.map_get("原子钟读数").unwrap().clone(),
                              unc: field_unc(&c.unc, "原子钟读数") });
        let d = registry_get("diff_time").unwrap()(&di, &cctx).unwrap();
        assert_eq!(hash_val(&d).unwrap(), "23ed5751c01ec9c0");
        // ONT-24 传播断言：出口包络 max(0.05, 0.001)＝0.05，不缩小
        assert_eq!(unc_envelope(&d.unc), 0.05);
        assert!(unc_envelope(&d.unc) >= inputs_unc_max(&di));
        let mut ti = Inputs::new();
        ti.push("数值", d);
        ti.push("阈值", Val { vtype: "数值".into(), data: VData::Float(60.0), unc: None });
        let g = registry_get("threshold_gate").unwrap()(&ti, &cctx).unwrap();
        assert_eq!(g.data.as_str().unwrap(), "pass");
        // 判定随流携带不确定度：threshold_gate 出口包络仍 0.05（参数零不确定度）
        assert_eq!(unc_envelope(&g.unc), 0.05);
        // 阈值收紧到 40.0 → fail（EVI-01：等于不过、大于不过）
        let mut ti2 = Inputs::new();
        ti2.push("数值", Val { vtype: "偏差量".into(), data: VData::Float(42.75), unc: Some(VData::Float(0.05)) });
        ti2.push("阈值", Val { vtype: "数值".into(), data: VData::Float(40.0), unc: None });
        let g2 = registry_get("threshold_gate").unwrap()(&ti2, &cctx).unwrap();
        assert_eq!(g2.data.as_str().unwrap(), "fail");
    }

    #[test]
    fn normalize_covers_python_ws_set() {
        // 全角空白 U+3000 与换行归一（card-b 口径）
        assert_eq!(normalize("次卡：多空白与换行。\n\n铁鸟　读夹具　不接真活。\nEND"),
                   "次卡：多空白与换行。 铁鸟 读夹具 不接真活。 end");
        // 大小写归一（card-a 口径）
        assert_eq!(normalize("The IRONBIRD plates keep the  铁鸟 honest."),
                   "the ironbird plates keep the 铁鸟 honest.");
        // U+001C–001F 也在 Python \s 集（与 Rust std is_whitespace 的差异点）
        assert_eq!(normalize("a\u{1c}\u{1d}b"), "a b");
        assert_eq!(normalize("  "), "");
    }
}
