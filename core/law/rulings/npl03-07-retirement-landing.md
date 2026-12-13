# NPL-03／NPL-07 退役落地补记：申报退役机制与 NPL-18 上游处置

签发人：moc（用户 2026-12-13「后面都是你代签就好了」授权 ZCode 代签，ZCode 代跑）。

本件是已签裁定 `core/law/rulings/device-identity-by-mount.md`（甲）的**落地补记**：甲第六节定 NPL-03／NPL-07 整条退役（乙案），R40-L1b 实跑时两处机制缺口挡住落地；本件只补这两处怎么落，不改甲的任何结论。已签正文不回改——照 `core/law/rulings/orphan-axiom-retirement-addendum.md` 的惯例另开补记。

## 一、为什么补

- **潮汐工具没有「申报退役」的机制**：`tide-poc` 的基线取 git HEAD 的 `generated/model/identities.tsv`，删条目在提交闸那一跑必落「无未申报删除」；`reconcile_identities` 又要求基线每条对回账本事件，而账本是每次从现记录重建的内存账（`formula_retired` 事件只有 TMP- 测试夹具会落）。结果：今天任何一条法条都删不掉。
- **NPL-18 的上游是 NPL-03**：`derived_from = ["NPL-03"]`，NPL-03 退役即悬空拒载。

## 二、申报退役机制（tide-poc 侧）

- 删条目须在 `core/law/rebases/*.toml` 里显式申报 `[[retire]]`：`fact_id`／`reason`／`ruling`（格式照同目录的 `[[rebase]]`）。
- 申报后：被退役条目在「无未申报删除」与「身份表对回账本」两处放行（它在本笔提交里正被删掉，账本无它的登记事件是正常的）。
- **不放宽别的**：未申报的删除照旧红；申报了却没真删的照旧红（申报无残留）；其余各道判据一字不动；`formula_retired` 事件型与账本只追加的口径不变。
- 这不是放宽门，是把「删条目须显式改基线」那句判据落到一个可写的申报位上。

## 三、NPL-18 上游处置

- NPL-18 保留：式子、公理上下文、语义标签一字不动。
- `derived_from` 清空（不再从 NPL-03 推导）：上游退役后无可推导的上游；NPL-18 自身有公理上下文 AX-CANON-SUBSET，含义不变。
- 身份因此变，须按现行办法申报 rebase（旧→新指纹一律工具现算）。

## 四、限度

- 本件只补这两处。甲第六节其余各条、NPL-04 订正件、判重口径一字不动。
- 申报退役只对「显式申报且真删」的条目放行，不改任何「计」的判据。
- 落地批改动的法源面（模型书、签名表、执法登记、rebases）照旧进法源覆盖门的补签队列，不因本件免签。

来源：R40-L1b 施工实跑（ZCode 读数 R579）；`core/law/rulings/device-identity-by-mount.md` 第六节；`toolkit/devices/tide-poc/src/tide_poc.py`（`baseline_diff`／`load_rebases`／`reconcile_identities`／`main`）；`core/law/rebases/canon-type.toml`（申报格式）。
