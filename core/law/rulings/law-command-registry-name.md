# 法源命令改登记名与键名形的补记（law-command-registry-name）

签发人：moc（用户 2026-12-15「同意，全部按照你的建议，继续推进。」授权 ZCode 代签，ZCode 代跑）。

## 一、为什么改

- 法源件里有两类命令值是位置串或写死的回落链：taskbook 政策件的 `gates／guide／handbook` 子命令、考题实跑的 `PYTHONPATH`、仓形标记与 `test_root` 回落链；health 政策件的确认命令模板。搬后这些值指向旧位或不经总台登记面，属「硬编码」而非「登记名」。
- 用户 2026-12-11 原话「你问我问题之前先看看我们之前的裁定，我都说了把所有的硬编码都要去除掉……那肯定是选甲。」（ZCode 读数 R364）：法源面剩余位置硬编码分三单并行清零，本组即其中的 W-11b（taskbook 政策件命令改登记名／键名＋health 模板＋去掉 `test_root` 硬编码回落链）。
- 合并笔另按用户 2026-12-11 裁定 R372：登记名是 sihankor 提供的工具；跑在别处时「工具用我们的、目录用对方的」——本组并入 c03t 时按此口径。

## 二、改了什么

- `37395865`（1 项）`core/law/taskbook-policy.toml`：`gates／guide／handbook` 改登记名；`[close.noise_band_diff].condition` 里的 gates 位置串改「gates 门」；profile 改新形＋`pythonpath_keys`；仓形标记改认登记名；删 `test_root` 回落链；补 `tests/runtime` 考题根；另删 `tests/` 裸段 1 处（B-045 留人工那处）。
- `4c878384`（1 项）`core/law/health-policy.toml`：确认命令模板改统一入口形（经 `python3 sih lesion …`）。
- `a28c412a`（2 项，合并提交）并入 c03t（`b4de9815`）：同键 `health-policy.toml`、`taskbook-policy.toml`；键表两边追加块全留、既有行不删不改。
- 合计 **3 笔／4 个缺项行**，均为 `policy_changed`。

## 三、影响面与不在本件范围

- 影响面：命令值改登记名／键名；产品侧 `_run` 改经总台 `desk_gateway.call(face=cli)`；未命中前缀 fail-closed；验收 grep 旧形零输出；taskbook 家族测试红数上涨系「测试钉旧命令形状」的既有件（工单禁改测试），不在本件修。
- 不在本件：不改产品码（同批已在同支提交，本件只记法源面）、不改测试件、不并主干、不推送。

## 四、如实记

- 依据层：① 仓内**无**直接管本笔的已签裁定；`taskbook-law`／`health-law` 仍是待签草稿，不构成依据；`hardcoding-guard-scope`（已签）只定口径。② 无其它仓内书面件直接管本笔。③ 仓外施工材料：监督账 `supervision.ndjson` 第 1606 行（R364 原文，含用户原话与 W-11b 范围）；第 1624 行（R372 原文与口径）；施工报告 `REPORT-zc-w11b-taskbook.md` 第 3–12 行（三笔与改法）；合并报告 `REPORT-zc-b170-integ21.md` 第 9 行（`a28c412a` 七件与键表断言）。时间（2026-12-11）与内容（逐行、逐命令）对得上。
- 置信度：**中高**（用户原话在 R364 逐字引，派工与报告逐笔对得上；R372 是 ZCode 裁定并列入监督账，范围到「合并口径」而非逐值）。
- 起草出自 R40-W7-basis 只读探查单；银标口径：与起草者一致，非与用户逐条核过。签发（ZCode 按用户 2026-12-15 裁定复核后代签入仓）：所引提交皆在树且为终尖祖先；所引监督账行号逐条对得上；政策类提交仍在法源覆盖门红名单（须 D1 人签包，本件不代替包）。

来源：core/law/taskbook-policy.toml；core/law/health-policy.toml；core/paths.toml；ZCode 读数 R364、R372、R662
