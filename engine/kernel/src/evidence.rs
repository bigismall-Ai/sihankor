//! 独立复算件（independent_verifier）——证据族 EVI-01～03 的执法面消费者
//! （RUL preflight-screws §二），与 py/ironbird/evidence.py 同口径、零私设规则。
//!
//! 独立性边界（EVI-02 生产者不得自证的执行口径）：
//! - 只读两样东西——装配声明（plans.toml 的计划与验收门）＋夹具期望面（expect:*）；
//! - 零调用被验组件、零调用设备登记表（不跑任何设备 run）；
//! - 期望面读法与 Python 预测侧共用 [`crate::devices::expect_face_value`] 同式口径。
//!
//! 产出（EVI-01 三值）：pass＝期望面定值满足验收门；fail＝不满足；
//! unknown＝末台非期望面（效应件收尾）或期望面缺判据。
//! 入账（EVI-03 只存引用）：证据 id＝`ev:sha16(canonical{组件,门,夹具,生产者,判定})`
//! ——无时间戳无随机，与 Python 侧逐字节同式。

use std::path::Path;

use crate::canon::{canonical_json, JVal};
use crate::devices::{expect_face_value, WorldDocs};
use crate::gateway::{evaluate_accepts, Component, Task};
use crate::ledger::sha16;
use crate::{CoreError, CoreResult};

/// EVI-02：生产者身份常量（网关断言非担断言者／非执行者）。
pub const PRODUCER: &str = "independent_verifier";

/// 本件铭牌的出处裁定（铭牌册里按此过滤 independent_verifier 行，NPL-01 三格）。
const EVIDENCE_RULING: &str = "preflight-screws";

/// 证据引用（账面只存 id＋判定＋生产者，不存复算正文——EVI-03）。
#[derive(Debug, Clone)]
pub struct Evidence {
    pub id: String,
    pub verdict: String,
    pub producer: String,
}

/// 读本件铭牌（core/law/device-plates.toml 的 independent_verifier 行，
/// ruling=preflight-screws，NPL-01 三格；数据复用法源侧同一份文件）。
pub fn plate_present(root: &Path) -> CoreResult<()> {
    use crate::boundary::toml_in;
    let path = root.join("core/law/device-plates.toml");
    let text = std::fs::read_to_string(&path)
        .map_err(|e| CoreError::new(format!("读不到铭牌册 {path:?}：{e}")))?;
    let doc = toml_in::parse_toml(&text)?;
    let rows = doc
        .get("plate")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| CoreError::new("铭牌册无 plate 数组"))?;
    for row in rows {
        let get_str = |k: &str| row.get(k).and_then(|v| v.as_str());
        if get_str("id") == Some(PRODUCER) && get_str("ruling") == Some(EVIDENCE_RULING) {
            let missing = ["sig", "spec", "prov"]
                .iter()
                .filter(|k| get_str(k).map(|s| s.trim().is_empty()).unwrap_or(true))
                .collect::<Vec<_>>();
            if !missing.is_empty() {
                return Err(CoreError::new(format!(
                    "independent_verifier 铭牌三格不齐（NPL-01）：缺 {missing:?}"
                )));
            }
            return Ok(());
        }
    }
    Err(CoreError::new("铭牌册没有 independent_verifier（NPL-01 登记门）"))
}

fn evidence_id(comp: &Component, task: &Task, verdict: &str) -> CoreResult<String> {
    let body = JVal::Obj(vec![
        ("component".into(), JVal::s(&comp.id)),
        ("gate".into(), JVal::s(&comp.accepts.gate)),
        ("fixture".into(), JVal::s(&task.fixture_name)),
        ("producer".into(), JVal::s(PRODUCER)),
        ("verdict".into(), JVal::s(verdict)),
    ]);
    Ok(format!("ev:{}", sha16(&canonical_json(&body)?)))
}

/// 独立复算组件的验收判据：从夹具期望面重算，不调用被验组件（EVI-02 执法面）。
pub fn verify(comp: &Component, task: &Task, world: &WorldDocs) -> CoreResult<Evidence> {
    let doc = world
        .get(&task.fixture_rel)
        .ok_or_else(|| CoreError::new(format!("拿不到夹具世界：{}", task.fixture_rel)))?;
    let last = comp.steps.last().expect("steps 非空（加载已验）");
    let src = last.predict.as_deref().unwrap_or("");
    let verdict = if let Some(_key) = src.strip_prefix("expect:") {
        match expect_face_value(src, doc, &task.fixture_name) {
            Ok(expected) => evaluate_accepts(comp, &expected),
            Err(_) => "unknown".into(),          // 期望面缺判据：认不出，不猜
        }
    } else {
        "unknown".into()                          // 末台非期望面：无从独立复算
    };
    Ok(Evidence {
        id: evidence_id(comp, task, &verdict)?,
        verdict,
        producer: PRODUCER.into(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::devices::load_plates;
    use crate::gateway::load_plans;

    fn root() -> std::path::PathBuf {
        std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..")
    }

    fn world() -> WorldDocs {
        let mut w = WorldDocs::new();
        for name in ["card-a.toml", "card-b.toml", "card-c.toml", "clock.toml"] {
            let text = std::fs::read_to_string(
                std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                    .join("../../py/ironbird/fixtures")
                    .join(name),
            )
            .unwrap();
            w.insert(format!("py/ironbird/fixtures/{name}"), crate::boundary::toml_in::parse_toml(&text).unwrap());
        }
        w
    }

    #[test]
    fn verify_yields_three_valued_pass_on_expectation_face() {
        // 期望面满足门判据 → pass；判定口径与 Python evidence.verify 同式（id 逐字节同）
        let plans = load_plans(&root()).unwrap();
        let w = world();
        let card = plans.get("find_card_hits").unwrap();
        let task = Task {
            id: "T2".into(),
            fixture_name: "card-a".into(),
            fixture_rel: "py/ironbird/fixtures/card-a.toml".into(),
        };
        let e = verify(card, &task, &w).unwrap();
        assert_eq!(e.verdict, "pass");
        assert_eq!(e.producer, "independent_verifier");
        assert!(e.id.starts_with("ev:"));
        let clock = plans.get("clock_age_check").unwrap();
        let task1 = Task {
            id: "T1".into(),
            fixture_name: "clock".into(),
            fixture_rel: "py/ironbird/fixtures/clock.toml".into(),
        };
        let e1 = verify(clock, &task1, &w).unwrap();
        assert_eq!(e1.verdict, "pass");
        // 判值在三值闭集（EVI-01）
        assert!(["pass", "fail", "unknown"].contains(&e.verdict.as_str()));
    }

    #[test]
    fn evidence_id_matches_python_face() {
        // 证据 id 与 Python 侧逐字节同式：ev:sha16(canonical{组件,门,夹具,生产者,判定})
        // 向量出处：python3 实跑 py/ironbird/evidence.py verify（2026-10-24）
        let plans = load_plans(&root()).unwrap();
        let w = world();
        let clock = plans.get("clock_age_check").unwrap();
        let task1 = Task {
            id: "T1".into(),
            fixture_name: "clock".into(),
            fixture_rel: "py/ironbird/fixtures/clock.toml".into(),
        };
        let e1 = verify(clock, &task1, &w).unwrap();
        assert_eq!(e1.id, "ev:199044b744f9ecad");
        let card = plans.get("find_card_hits").unwrap();
        let task2 = Task {
            id: "T2".into(),
            fixture_name: "card-a".into(),
            fixture_rel: "py/ironbird/fixtures/card-a.toml".into(),
        };
        let e2 = verify(card, &task2, &w).unwrap();
        assert_eq!(e2.id, "ev:71305844ace7754f");
    }

    #[test]
    fn plate_registered_three_fields() {
        // NPL-01：铭牌在场三格齐（ruling=preflight-screws）
        assert!(plate_present(&root()).is_ok());
        let plates = load_plates(&root()).unwrap(); // 铁鸟七件过滤器不含本件
        assert!(!plates.contains_key(PRODUCER));
    }
}
