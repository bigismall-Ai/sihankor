# 孤儿公理退役批补记：计划外连带修改 4 处

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、补记缘由

- RUL orphan-axiom-retirement 的「改动清单」只列了计划内 6 项；落盘后跑全量门禁，暴露 4 处必须的连带修改，实际提交 11 件。
- 本件只补记事实，不改原裁定的决定与结论；原裁定正文按「签发即正文一字不动」保留。

## 二、四处连带修改

- Rust 测试去硬编码：rust/sihankor-core/tests/kernel_parity.rs 原断言 ctx_versions 恰为 512 组（2^9），公理减到 8 条后必红；改为按向量内公理条数现算 1usize << axioms.len()，测试名与注释同步去「512／九公理」。
- 说明文字同步：py/kernel_check.py 与 py/kernel_vectors.py 的注释去掉「512 组／九条公理」硬编码，改为「全部公理子集／2^n 组」。
- 报告重渲：Rust 源文件一变，generated/ironbird/crosscheck.md 里的 rust@ 源哈希即陈旧，按门禁要求重跑 py/ironbird/crosscheck.py 重渲。
- 复验：上述改完重跑 py/gates.py，廿二道门 22/22 绿；零公式引用未变，generated/model/identities.tsv 与 model-index.md 仍一字未动。

## 三、边界

- 本件不构成对 RUL orphan-axiom-retirement 的修订：退役决定、内存夹具迁移、零指纹结论均照原裁定。
- 后续若再发现计划外改动，照本件惯例另开补记，不回改已签发正文。

来源：2026-11-07 会话（用户裁定：为 orphan-axiom-retirement 补记计划外连带修改 4 处）。
