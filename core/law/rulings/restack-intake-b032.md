# 迁移线重新叠到新主干的补记（restack-intake-b032）

签发人：moc（用户 2026-12-15「同意，全部按照你的建议，继续推进。」授权 ZCode 代签，ZCode 代跑）。

## 一、为什么改

- 账本线（活页账生产切换）已并主干并切生产、其签核包已入主干；迁移线此前从旧主干切出，须重新叠到新主干才能继续施工。ZCode 派 B-30 之前的收叠单（B-032）；提交信息原文「重新叠到新主干（账本线已并主干并切生产；合并不改语义）」。
- 这笔是合并提交：父一＝迁移线尖 `6b2e9783`，父二＝主干尖 `5163a4ec`（＝账本代码尖＋值支 `ede00329`＋签核包入仓那一笔）。所以它带进法源面的内容都是**主干侧已经存在、已经签过**的内容，不是迁移线新立的法。

## 二、改了什么

- `57e58f1c`（lawcov 点名 1 项 `policy:core/law/ledger-policy.toml[policy_changed]`）：按父一→本笔快照差，本笔带入
  - `core/law/ledger-policy.toml` 新增 `[page.mode]` 段（`read_mode = "page_ledger"`、`write_mode = "page_ledger_only"`、`session_env` 一枚）＋注释；内容与主干侧逐字相同；
  - 同笔带入 `core/law/rulings/routec-convention.md`（裁定甲，主干侧已签发）与 `core/law/cli-registry.toml` 三条册外命令登记行（不入 lawcov 政策点数，按同一口径记）。
- 合计 **1 笔／1 个缺项行**。

## 三、影响面与不在本件范围

- 影响面：法源面取主干侧内容，语义与主干一致；合并冲突 11 件逐块按「账本线语义取主干、迁移线语义保留」解；未改任何政策语义。
- 不在本件：不重立法源（主干内容已有签核包）、不改账本模式值、不并主干再次提交、不推送。

## 四、如实记

- 依据层：① 仓内**有**已签依据可引：`routec-convention.md`（裁定甲，2026-12-08 签发，本笔带进的就是它）与已签人签包 `CUTOVER-01`（窗口 `aeb75fe2..ede00329` 七笔、签署人 moc，落在 `records/signoff/packets/CUTOVER-01.json`，其 changes 含 `ledger-policy.toml` 七条）。② 仓内书面件：`core/law/ledger-policy.toml` 的 `[page.mode]` 段头注写明判据出处（R97.1／R98.4／R98.5）。③ 仓外施工材料：监督账 `supervision.ndjson` 第 823 行（R97 裁定「判据住 ledger-policy 新段 [page.mode]」）；`REPORT-zc-b032-restack.md` 第 1–3 行（父二与「账本线已并主干、已签、已切生产」）。时间（2026-12-09）与内容（父二身份、段内容）对得上。
- 机械红因（如实）：lawcov 要求覆盖事件在改动**之后**进树；CUTOVER-01 签在主干、先于本合并，故同键旧包判「改动前已进树、不能覆盖本次」。补签时应引 CUTOVER-01 与 routec 签发记录作理由，不改判据。
- 置信度：**高**（内容逐字等于主干侧已签内容；红因是覆盖时点而非依据缺失）。但「本合并动作本身是否需另签」仍须 ZCode／用户确认，故另立本草稿。
- 起草出自 R40-W7-basis 只读探查单；银标口径：与起草者一致，非与用户逐条核过。签发（ZCode 按用户 2026-12-15 裁定复核后代签入仓）：所引提交皆在树且为终尖祖先；所引监督账行号逐条对得上；政策类提交仍在法源覆盖门红名单（须 D1 人签包，本件不代替包）。

来源：core/law/ledger-policy.toml；core/law/rulings/routec-convention.md；core/law/cli-registry.toml；records/signoff/packets/CUTOVER-01.json；ZCode 读数 R97、R662
