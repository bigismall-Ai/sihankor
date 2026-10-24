//! 法源侧数据件读入（law_in）——模型书（core/mathematical-model/*.toml 顶层）
//! 与公理册（core/law/axioms/*.toml）的 [[formula]]／[[axiom]] 行，经
//! [`crate::boundary::toml_in`] 转成自有 [`crate::data::TVal`] 后取行
//! （判卷机核心 v1 的进界面；外部 toml crate 不出本目录——RUL rust-core-v0 §二）。
//!
//! 零私设规则：只读法源同一份数据文件，文件按名序（Python sorted(glob) 同序）；
//! `_material` 分区不参与（顶层 `*.toml` 才是模型书——Python load_records 口径）。

use crate::boundary::toml_in::parse_toml;
use crate::data::TVal;
use crate::identity::FormulaRec;
use crate::{CoreError, CoreResult};
use std::path::Path;

/// 读目录下全部 `*.toml`（按文件名序）的解析结果＋文件名。
fn read_toml_dir(dir: &Path, what: &str) -> CoreResult<Vec<(String, TVal)>> {
    let mut names: Vec<String> = std::fs::read_dir(dir)
        .map_err(|e| CoreError::new(format!("读不到{what}目录 {dir:?}：{e}")))?
        .filter_map(|e| e.ok())
        .map(|e| e.file_name().to_string_lossy().to_string())
        .filter(|n| n.ends_with(".toml"))
        .collect();
    names.sort(); // Python sorted(glob) 同序（按文件名）
    let mut out = Vec::with_capacity(names.len());
    for fname in names {
        let path = dir.join(&fname);
        let text = std::fs::read_to_string(&path)
            .map_err(|e| CoreError::new(format!("读不到 {path:?}：{e}")))?;
        out.push((fname, parse_toml(&text)?));
    }
    Ok(out)
}

/// 模型书公式行（Python `load_records` 同构：顶层 *.toml 的 [[formula]]，文件序）。
/// 附来源文件名（stem），供对表报告点名。
pub fn load_model_records(root: &Path) -> CoreResult<Vec<(String, FormulaRec)>> {
    let dir = root.join("core/mathematical-model");
    let mut out = Vec::new();
    for (fname, doc) in read_toml_dir(&dir, "模型书")? {
        let rows = doc
            .get("formula")
            .and_then(|v| v.as_arr())
            .ok_or_else(|| {
                CoreError::new(format!("模型书 {fname} 无 [[formula]] 行（顶层 *_material 分区不参与）"))
            })?;
        for row in rows {
            let fact_id = row
                .get("fact_id")
                .and_then(|v| v.as_str())
                .ok_or_else(|| CoreError::new(format!("模型书 {fname} 公式行缺 fact_id")))?
                .to_string();
            let expression = row
                .get("expression")
                .and_then(|v| v.as_str())
                .ok_or_else(|| CoreError::new(format!("公式 {fact_id} 缺 expression")))?
                .to_string();
            let axiom_context: Vec<String> = row
                .get("axiom_context")
                .and_then(|v| v.as_arr())
                .ok_or_else(|| CoreError::new(format!("公式 {fact_id} 缺 axiom_context")))?
                .iter()
                .map(|v| {
                    v.as_str().map(|s| s.to_string()).ok_or_else(|| {
                        CoreError::new(format!("公式 {fact_id} 的 axiom_context 有非串项"))
                    })
                })
                .collect::<CoreResult<_>>()?;
            let derived_from: Vec<String> = row
                .get("derived_from")
                .map(|v| {
                    v.as_arr()
                        .ok_or_else(|| {
                            CoreError::new(format!("公式 {fact_id} 的 derived_from 非表"))
                        })?
                        .iter()
                        .map(|v| {
                            v.as_str().map(|s| s.to_string()).ok_or_else(|| {
                                CoreError::new(format!("公式 {fact_id} 的 derived_from 有非串项"))
                            })
                        })
                        .collect::<CoreResult<_>>()
                })
                .transpose()?
                .unwrap_or_default();
            out.push((
                fname.trim_end_matches(".toml").to_string(),
                FormulaRec { fact_id, expression, axiom_context, derived_from },
            ));
        }
    }
    if out.is_empty() {
        return Err(CoreError::new("模型书目录为空（顶层 *.toml 无 [[formula]]）"));
    }
    Ok(out)
}

/// 公理册行（Python `load_axioms` 同构：law/axioms/*.toml 的 [[axiom]]，文件序）。
/// 返回 (axiom_id, statement)；版本由 identity::axiom_version 派生（无手写 version）。
pub fn load_axiom_rows(root: &Path) -> CoreResult<Vec<(String, String)>> {
    let dir = root.join("core/law/axioms");
    let mut out = Vec::new();
    for (fname, doc) in read_toml_dir(&dir, "公理册")? {
        let rows = doc.get("axiom").and_then(|v| v.as_arr()).ok_or_else(|| {
            CoreError::new(format!("公理册 {fname} 无 [[axiom]] 行"))
        })?;
        for row in rows {
            let axiom_id = row
                .get("axiom_id")
                .and_then(|v| v.as_str())
                .ok_or_else(|| CoreError::new(format!("公理册 {fname} 行缺 axiom_id")))?
                .to_string();
            let statement = row
                .get("statement")
                .and_then(|v| v.as_str())
                .ok_or_else(|| CoreError::new(format!("公理 {axiom_id} 缺 statement")))?
                .to_string();
            out.push((axiom_id, statement));
        }
    }
    if out.is_empty() {
        return Err(CoreError::new("公理册目录为空（law/axioms/*.toml 无 [[axiom]]）"));
    }
    Ok(out)
}

/// 公理表（id→版本）：身份重算的输入面（Python `AXIOMS` 的 version 投影）。
pub fn axiom_version_table(root: &Path) -> CoreResult<std::collections::BTreeMap<String, String>> {
    let mut out = std::collections::BTreeMap::new();
    for (axiom_id, statement) in load_axiom_rows(root)? {
        out.insert(axiom_id, crate::identity::axiom_version(&statement));
    }
    Ok(out)
}
