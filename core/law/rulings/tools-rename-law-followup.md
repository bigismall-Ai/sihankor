# 名册与法源随 tools 改名的补记（tools-rename-law-followup）

签发人：moc（用户 2026-12-15「同意，全部按照你的建议，继续推进。」授权 ZCode 代签，ZCode 代跑）。

## 一、为什么改

- 用户 2026-12-09 批注六项分叉（ZCode 编 R173–R178），第一项原文口径：AI 调工具的运行时网关退出「总台」命名、「它就是 tools」。方案线据此把 `engine/runtime/sihruntime/gateway.py` 改名为 `tools.py`、类 `Gateway`→`Tools`，全仓 import／调用点随改（266 处／62 件）。
- 码面改名之后，法源与名册里仍写着旧件名／旧类名（执法点在场检查按位置与符号对表，不改即红），故需一笔「名册／法源／账据随改名」。谁派：ZCode 派 B-048，属同一 R173 令的收尾，不是新立法。

## 二、改了什么

- `b3421b0b`（lawcov 点名 2 项：`approval-auth-policy.toml`、`guard-policy.toml`，均 `policy_changed`）：随改名把法源件里的旧件名／旧类名改成现名（`engine/runtime/sihruntime/tools.py:Tools`），位置一并跟到搬后位；同笔另改 `core/law/enforcement-registry.toml`（21 行 enforcers 与注记）、`model-coverage.toml`（2 行 unit 名）、`layer-boundary-loading.toml`（`code=`／`dst=`／结构断言里的类名）、`liveness-policy.toml` 注记、`rulings/selfhost-bridge-law.md`、`_material/claims.toml` 出处行，以及归属表 `ownership.csv` 的 evidence 列 41 行（这些件不入 lawcov 政策面点数，按同一口径一并记）。
- 合计 **1 笔／2 个缺项行**。

## 三、影响面与不在本件范围

- 影响面：只改名与位置；执法点在场检查由旧名找不到→能找到；法源语义、判据、门表一条未改；装载自检红 0。同批另有文档与钩子门一笔、guard 词典两件因全文哈希锁回退一笔（不在 lawcov 面）。
- 不在本件：不改码面改名本体（已在同支前一笔）、不改测试件、不并主干、不推送。

## 四、如实记

- 依据层：① 仓内**无**直接管本笔的已签裁定（`enforcement-registry-law` 等仍为待签草稿，不构成依据）。② 无其它仓内书面件直接管本笔。③ 仓外施工材料：监督账 `supervision.ndjson` 第 1023 行（R173–R178 六项分叉与第一项口径）、第 1082 行（B-17 交工亲核：改名 266 处／62 件、名册／法源随改）；施工报告 `REPORT-zc-b048-rename-tools.md` 第 10–14 行（§2 逐件清单与「位置一并跟到搬后位，否则执法点在场检查必红」）。时间（2026-12-09）与内容（逐件、逐行）对得上。
- 置信度：**中高**（有用户批注的 R173 原始口径与派工报告逐件对表；改名本体属方向已定、收尾跟随）。
- 起草出自 R40-W7-basis 只读探查单；银标口径：与起草者一致，非与用户逐条核过。签发（ZCode 按用户 2026-12-15 裁定复核后代签入仓）：所引提交皆在树且为终尖祖先；所引监督账行号逐条对得上；政策类提交仍在法源覆盖门红名单（须 D1 人签包，本件不代替包）。

来源：core/law/enforcement-registry.toml；core/law/approval-auth-policy.toml；core/law/guard-policy.toml；core/law/model-coverage.toml；core/law/layer-boundary-loading.toml；ZCode 读数 R173、R662
