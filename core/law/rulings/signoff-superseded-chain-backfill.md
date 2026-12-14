# 核签政策修订链补记法源路径清零前现版的补记（signoff-superseded-chain-backfill）

签发人：moc（用户 2026-12-15「同意，全部按照你的建议，继续推进。」授权 ZCode 代签，ZCode 代跑）。

## 一、为什么改

- 法源路径值清零批（`cb2edba1`）改了 `core/law/signoff-policy.toml` 的三处路径值（包仓＝`records/signoff/packets`、授权账与包仓＝`records/ledger/mandates/…`），政策指纹随之从 `sp:8e175c9ec8457473` 变为 `sp:07cb4baa925514ef`。
- 有 35 个证据包签在清零前的现版下（其中 18 包因指纹失配被核签门判红）；政策本有 `[[superseded]]` 修订链机制，但链上少了这一版。用户 2026-12-10 批注「你帮我签了」，ZCode 代签（读数 R321）：范围只这一笔——在修订链末尾追加一块，形状字段照旧版逐字段抄；只追加、其余一字不改、不覆盖并主干与推送。

## 二、改了什么

- `df48130b`（1 项）`core/law/signoff-policy.toml`：`[[superseded]]` 链 9→10 块，新增 `fingerprint = "sp:8e175c9ec8457473"` 一块（`packet_sections`／`packet_fields` 16 项／`digest_keys`／`human_event_keys` 六键＋neighbors 逐字段与旧版同）；`git diff` 18 行全为新增、无删除。
- `4af85e55`（1 项，合并提交）并入 c03f（`0c6594cf`）：同键 `signoff-policy.toml`，改动面即上笔（另一处页账签核篡改例取页属同支测试侧修复）。
- 合计 **2 笔／2 个缺项行**，均为 `policy_changed`。

## 三、影响面与不在本件范围

- 影响面：只追加一块历史政策版；目标测试件 1 红转绿（problems 空、signed=1、drift=0）；换政策指纹会踩一条既有测试对文件序的隐含假设（`test_tamper_page_field_red` 绿→红），真错在测试件不在法源，本件不修；四道闸两提交读数逐字相同。
- 不在本件：不重签任何证据包、不改核签档位与判据、不并主干、不推送。

## 四、如实记

- 依据层：① 仓内**无**这一补记的已签裁定；`signoff-packet`（已签）只立五件套与字段闭集，`signoff-scope-v2`（已签）只分内容类／方向类，均不直接管本笔的链块。② 无其它仓内书面件直接管本笔。③ 仓外施工材料：监督账 `supervision.ndjson` 第 1508 行（R321 原文：「签字范围（只这一笔）：core/law/signoff-policy.toml 的 [[superseded]] 修订链末尾追加一块 fingerprint = "sp:8e175c9ec8457473"……硬边界：只追加、既有 9 个块与 [policy] 段及其它内容一字不改」）；派单 `R313`／`R323`（第 1493／1513 行）；施工报告 `REPORT-doubao-f06-signoff-superseded.md` 第 5、20–38 行。时间（2026-12-10）与内容（指纹、块形逐字段）对得上。
- 置信度：**高**（有用户本人签字记录 R321，范围与改动逐字相符；指纹与旧版逐字段亲算对上）。
- 起草出自 R40-W7-basis 只读探查单；银标口径：与起草者一致，非与用户逐条核过。签发（ZCode 按用户 2026-12-15 裁定复核后代签入仓）：所引提交皆在树且为终尖祖先；所引监督账行号逐条对得上；政策类提交仍在法源覆盖门红名单（须 D1 人签包，本件不代替包）。

来源：core/law/signoff-policy.toml；core/law/rulings/signoff-packet.md；core/law/rulings/signoff-scope-v2.md；ZCode 读数 R321、R662
