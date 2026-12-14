# 撤已退役「提交门」变异面的补记（commit-gate-mutation-face-retire）

签发人：moc（用户 2026-12-15「同意，全部按照你的建议，继续推进。」授权 ZCode 代签，ZCode 代跑）。

## 一、为什么改

- 提交门（旧提交钩子）已按用户令 2026-12-09 退役，靶件不在树；`core/law/mutation-policy.toml` 里仍留着一块 `[[face]] name="提交门"` 及其变异登记 `core/law/mutations/hookgate.mutations`，使变异对照「补齐后复扫必须为零」始终红（面集点名一块没有靶的变异面）。
- 用户 2026-12-10 批注「同意你帮我签字」，ZCode 代签（读数 R310）：签字范围只这一笔——撤 `mutation-policy.toml` 的「提交门」面并连 `hookgate.mutations` 一并撤下；边界明写「不动 6 个在役门、不动 GRA-14 一行、不覆盖并主干与推送」。

## 二、改了什么

- `a30fc129`（1 项）：删 `core/law/mutation-policy.toml` 的 `[[face]] name="提交门"` 块；删孤儿 `core/law/mutations/hookgate.mutations`。改前 `missing_faces()`＝`Lists differ: ['提交门'] != []`、`policy_problems()` 8 条；只撤面复扫 `MISSING: []`，一并撤孤儿后 `PROBLEMS: 5`（余 5 条皆搬前既有）。
- `38eee8f5`（1 项，合并提交）：并入 c03b（`ee8462c7`）——本笔按父→本笔快照差计，同键 `mutation-policy.toml`，改动面即上笔及其同支修复。
- 合计 **2 笔／2 个缺项行**，均为 `policy_changed`。

## 三、影响面与不在本件范围

- 影响面：只减一块已无靶的变异面与其登记；6 个在役门的面一条未动，`enforcement-registry.toml`（GRA-14）一字未改；撤后复扫红数 8→5，余 5 条与搬前同因。
- 后续事实（如实记，不影响本笔的授权）：提交门随后按用户 2026-12-11／12 的令以「薄壳＋判据真身」重建，`mutation-policy.toml` 里「提交门」面与其变异登记又按当前树恢复并在 2026-12-13 另立补记 `hookgate-mutation-reanchor`。本件只记 2026-12-10 这一撤，不回改后续恢复。
- 不在本件：不撤其它门、不改 GRA-14、不并主干、不推送。

## 四、如实记

- 依据层：① 仓内**无**这一撤的已签裁定（只有 2026-12-13 的 `hookgate-mutation-reanchor`，记的是恢复后的靶件随迁，不是这一撤）。② 无其它仓内书面件直接管这一撤。③ 仓外施工材料：监督账 `supervision.ndjson` 第 1482 行（R310 原文：「签字范围（只这一笔）：core/law/mutation-policy.toml 里已退役的「提交门」面……连同 core/law/mutations/hookgate.mutations 一并撤下」）；派单 `R313`（第 1493 行）与 `R324`（第 1514 行）；施工报告 `REPORT-zc-f02-mutation-roadmap.md` 第 5–13 行；合并、验收 `REPORT-zc-b153-integ11.md` 第 5 行。时间（2026-12-10）与内容（面块与孤儿件逐件）对得上。
- 置信度：**高**（有用户本人签字记录 R310，范围与改动逐字相符）。
- 起草出自 R40-W7-basis 只读探查单；银标口径：与起草者一致，非与用户逐条核过。签发（ZCode 按用户 2026-12-15 裁定复核后代签入仓）：所引提交皆在树且为终尖祖先；所引监督账行号逐条对得上；政策类提交仍在法源覆盖门红名单（须 D1 人签包，本件不代替包）。

来源：core/law/mutation-policy.toml；core/law/mutations/hookgate.mutations（撤前）；core/law/rulings/hookgate-mutation-reanchor.md；ZCode 读数 R310、R662
