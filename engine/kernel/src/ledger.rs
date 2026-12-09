//! 账本（ledger）——事件闭集六型（batch／dev.record／flow／ebb／evidence／gate，
//! 与铁鸟一致——evidence 为 EVI-03 引用形态事件，RUL preflight-screws §二）
//! ＋哈希链，逐字节复刻 py/tide_poc.py 的机制：
//! - `sha16(s)`＝`hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]`；
//! - 事件哈希＝`sha16(prev + "|" + type + "|" + canonical_json(payload))`；
//! - `prev` 链自 GENESIS（`"0" * 16`）；
//! - 序列化行＝`json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n"`
//!   （键序 hash／payload／prev／t／type）。
//! 无时间戳无随机，重跑字节确定（与铁鸟账本逐字节对表的根基）。

use crate::boundary::crypto;
use crate::canon::{canonical_json, JVal};
use crate::CoreResult;

/// 创世 prev（Python `tp.GENESIS`＝"0"×16）。
pub const GENESIS: &str = "0000000000000000";

/// sha256 十六进制取前 16 位（小写）——Python `tide_poc.sha16` 逐字节同式。
pub fn sha16(s: &str) -> String {
    let digest = crypto::sha256(s.as_bytes());
    let mut hex = String::with_capacity(16);
    for b in &digest[..8] {
        hex.push_str(&format!("{:02x}", b));
    }
    hex
}

/// 账本事件（字段与铁鸟事件同构：type／payload／t／prev／hash）。
#[derive(Debug, Clone)]
pub struct Event {
    pub etype: String,
    pub payload: JVal,
    pub t: usize,
    pub prev: String,
    pub hash: String,
}

impl Event {
    /// 复算本事件的哈希（链验用：`sha16(prev|type|body)`）。
    pub fn recompute_hash(&self) -> CoreResult<String> {
        let body = canonical_json(&self.payload)?;
        Ok(sha16(&format!("{}|{}|{}", self.prev, self.etype, body)))
    }

    /// 序列化成一行（Python `gateway.json_line` 同式）。
    pub fn to_line(&self) -> CoreResult<String> {
        let obj = JVal::Obj(vec![
            ("type".into(), JVal::s(&self.etype)),
            ("payload".into(), self.payload.clone()),
            ("t".into(), JVal::Int(self.t as i64)),
            ("prev".into(), JVal::s(&self.prev)),
            ("hash".into(), JVal::s(&self.hash)),
        ]);
        Ok(canonical_json(&obj)? + "\n")
    }
}

/// 追加式账本（Python `tp.LEDGER` 的内核形态）。
#[derive(Debug, Default, Clone)]
pub struct Ledger {
    pub events: Vec<Event>,
}

impl Ledger {
    pub fn new() -> Self {
        Ledger { events: Vec::new() }
    }

    /// 追加一条事件（Python `tp.append_event` 同式）。
    pub fn append(&mut self, etype: &str, payload: JVal) -> CoreResult<()> {
        let prev = self
            .events
            .last()
            .map(|e| e.hash.clone())
            .unwrap_or_else(|| GENESIS.to_string());
        let body = canonical_json(&payload)?;
        let hash = sha16(&format!("{}|{}|{}", prev, etype, body));
        self.events.push(Event {
            etype: etype.to_string(),
            payload,
            t: self.events.len(),
            prev,
            hash,
        });
        Ok(())
    }

    /// 账本头（空账本＝GENESIS）。
    pub fn head(&self) -> String {
        self.events.last().map(|e| e.hash.clone()).unwrap_or_else(|| GENESIS.to_string())
    }

    /// 整本序列化（Python `gateway.serialize_ledger` 同式）。
    pub fn serialize(&self) -> CoreResult<String> {
        let mut out = String::new();
        for ev in &self.events {
            out.push_str(&ev.to_line()?);
        }
        Ok(out)
    }

    /// 哈希链逐条重算（Python `tide_poc.verify_chain`／`gateway.chain_verify` 同式；
    /// t＝行位也查——R-08 五本对齐：只篡 t 也要红，t 不入哈希体故须单查）。
    pub fn chain_verify(&self) -> CoreResult<bool> {
        let mut prev = GENESIS.to_string();
        for (i, ev) in self.events.iter().enumerate() {
            if ev.t != i || ev.prev != prev || ev.recompute_hash()? != ev.hash {
                return Ok(false);
            }
            prev = ev.hash.clone();
        }
        Ok(true)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // 向量出处：python3 实跑 py/tide_poc.py（2026-10-24）。

    #[test]
    fn sha16_python_vectors() {
        for (s, want) in [
            ("{}", "44136fa355b3678a"),
            ("铁鸟", "96e68ca4d8857fd1"),
            ("abc", "ba7816bf8f01cfea"),
            ("", "e3b0c44298fc1c14"),
        ] {
            assert_eq!(sha16(s), want, "sha16({s:?})");
        }
    }

    #[test]
    fn chain_and_line_format_match_python() {
        let mut led = Ledger::new();
        led.append("batch", JVal::Obj(vec![("a".into(), JVal::Int(1))])).unwrap();
        led.append("gate", JVal::Obj(vec![
            ("verdict".into(), JVal::s("pass")),
            ("passed".into(), JVal::Bool(true)),
        ]))
        .unwrap();
        assert!(led.chain_verify().unwrap());
        let text = led.serialize().unwrap();
        let lines: Vec<&str> = text.lines().collect();
        assert_eq!(lines.len(), 2);
        // 键序（sort_keys）：hash < payload < prev < t < type；分隔符 ", "／": "
        assert!(lines[0].starts_with("{\"hash\": "));
        assert!(lines[0].contains(", \"payload\": {\"a\": 1}, \"prev\": \"0000000000000000\", \"t\": 0, \"type\": \"batch\"}"));
        assert!(lines[1].contains(&format!("\"prev\": \"{}\"", led.events[0].hash)));
        assert!(lines[1].ends_with(", \"t\": 1, \"type\": \"gate\"}"));
        // 手工重算第二事件的哈希（Python 同式：sha16(prev|gate|body)）
        let body = "{\"passed\": true, \"verdict\": \"pass\"}";
        assert_eq!(
            sha16(&format!("{}|gate|{body}", led.events[0].hash)),
            led.events[1].hash
        );
        // 篡改检出（闸可杀同式）
        let mut bad = led.events[1].clone();
        if let JVal::Obj(rows) = &mut bad.payload {
            rows[0].1 = JVal::s("unknown");
        }
        let mut led2 = Ledger::new();
        led2.events = vec![led.events[0].clone(), bad];
        assert!(!led2.chain_verify().unwrap());
    }

    // R-08（fv 一期 2026-11-15）五本对齐：「只篡 t」也要红——t 不入哈希体
    // （hash＝sha16(prev|type|payload)），链验不单查 t 就看不见行号被挪。
    // 与 python 侧考题（runtime/tests/test_fv_phase1 跨语言对齐）同一份语义
    // 样本：末行 t 改 99，prev/hash 全不动，五本同答「红」。
    #[test]
    fn chain_tamper_t_only_detected() {
        let mut led = Ledger::new();
        led.append("batch", JVal::Obj(vec![("k".into(), JVal::Int(1))])).unwrap();
        led.append("dev.record", JVal::Obj(vec![("device".into(), JVal::s("clock"))])).unwrap();
        led.append("gate", JVal::Obj(vec![("verdict".into(), JVal::s("pass"))])).unwrap();
        assert!(led.chain_verify().unwrap(), "原账须绿");
        let mut tam = led.clone();
        tam.events[2].t = 99; // 只篡 t：prev/hash 全不动
        assert!(!tam.chain_verify().unwrap(), "只篡 t 必须检出（修前漏检＝红）");
    }
}
