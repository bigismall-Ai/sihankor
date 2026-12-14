# 内存上限措辞改看门狗的补记（shell-isolation-memory-wording）

签发人：moc（用户 2026-12-15「同意，全部按照你的建议，继续推进。」授权 ZCode 代签，ZCode 代跑）。

## 一、为什么改

- `core/law/shell-isolation-policy.toml` 第 25 行原注释写「内存上限（MB）——RLIMIT_AS 执法。」；实测 macOS 上没有 `RLIMIT_AS` 执法面（空转），真正掐内存的是总台父面的看门狗（Linux 另有 `RLIMIT_AS` 硬顶）。原措辞与实况不符。
- 用户 2026-12-12 批复「同意修改」（ZCode 读数 R490）：批准改这一行措辞，范围仅此一行注释，别的文件与行不动；不含签字、不含推送。

## 二、改了什么

- `6b773325`（1 项 `policy:core/law/shell-isolation-policy.toml[policy_changed]`）：该行注释改为「内存上限（MB）——总台父面看门狗掐（macOS 软保证；Linux 另有 RLIMIT_AS 硬顶）」；同笔无代码、无判据、无其它行改动。
- 合计 **1 笔／1 个缺项行**。

## 三、影响面与不在本件范围

- 影响面：纯注释措辞；判据与孪生件（Linux 硬顶）语义未变；无测试受影响。
- 不在本件：不改内存上限值、不改看门狗实现、不改 `RLIMIT_AS` 落点、不并主干、不推送。

## 四、如实记

- 依据层：① 仓内**无**已签裁定直接管这一行（`hardcoding-guard-scope` 等不涉本笔）。② 无其它仓内书面件直接管本笔。③ 仓外施工材料：监督账 `supervision.ndjson` 第 1802 行（R490 原文：「批准改政策件 core/law/shell-isolation-policy.toml 第 25 行的措辞——原文……改为……范围仅此一行注释」）；派单 `R36-MEM3-doubao-law-wording.md`；施工回报 `r36mem3-work/reply.json`。时间（2026-12-12）与内容（逐字对得上）相符。
- 置信度：**高**（用户「同意修改」逐字记录，改动与批准范围逐字同）。
- 起草出自 R40-W7-basis 只读探查单；银标口径：与起草者一致，非与用户逐条核过。签发（ZCode 按用户 2026-12-15 裁定复核后代签入仓）：所引提交皆在树且为终尖祖先；所引监督账行号逐条对得上；政策类提交仍在法源覆盖门红名单（须 D1 人签包，本件不代替包）。

来源：core/law/shell-isolation-policy.toml；ZCode 读数 R490、R662
