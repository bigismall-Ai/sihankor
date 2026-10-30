# 铭牌一设备一卡（声明面与聚合面分开）

本件把铭牌从“一张人改大表”拆成一设备一卡：`core/law/plates/<id>.toml` 是人写的声明面；`core/law/device-plates.toml` 降为机器生成的聚合面，手改即红。消费方路径一律不变。

## 一、两面与所有权

- **声明面**（人写，随裁定改）：`core/law/plates/<id>.toml`，一设备一卡，仍含 `id／sig／spec／prov／ruling／impl／spec_sections`（可选 `watch／sealed`）。
- **聚合面**（生成物）：`core/law/device-plates.toml`，由 `py/platec.py` 从卡汇总，按 id 排序、键序固定、同料同字节；转写器指纹（`transcriber.plate_version`）仍取聚合面全文哈希，口径不变。
- **只读索引**：`generated/model/plate-map.tsv` 照旧由 `platec --write` 重渲。
- 两张生成面手改即红（新鲜度），改铭牌只能改卡。

## 二、判据与执法

- 改牌门（RUL plate-change-guard）的登记位从 `device-plates.toml` 改为 `core/law/plates/`：卡一动，同笔提交须带已签发裁定，且裁定须是本件／`plate-authority`／`plate-change-guard`之一，或被某张卡引用。
- 聚合面与卡不一致 ⇒ 覆盖门红（`platec --check` 内“聚合面与铭牌卡不一致”一条），pre-commit 的 `--staged` 面同样拦。
- 消费方（`py/transcriber.py`、`py/coverage.py`、`py/guide.py`、`py/ironbird/devices.py`、`py/ironbird/evidence.py`）继续读聚合面，本批不改一行消费代码——生成面承旧路径。

## 三、本批实做

- 17 张在册牌一次拆成 17 张卡（不设旧牌豁免）；卡文件头注声明“一设备一卡、聚合面生成”。
- `py/platec.py` 增 `render_aggregate`（卡→聚合面渲染）、`load_card_rows`（读声明面）、`tval`（固定值渲染）；`--write` 同时重渲两件生成面；`--check` 增“聚合面新鲜”一条。
- 自检增：渲染确定性、聚合面回读与卡等价、聚合面手改即红。

## 四、限度

- 卡的**文件粒度**只到设备：一设备多实现（如 TUI 与 Web 共用引擎）仍写一张卡，不在卡内分层。
- 生成面仍是法源目录内的文件（`core/law/device-plates.toml`），不搬去 `generated/`——搬会动五个消费方的路径与转写器指纹口径，收益不抵风险，留待有明确需要再议。
- 本件只改载体与执法位，不改任何公式、不改铭牌的登记口径（三格＋impl＋锚点）。

来源：2026-10-30 用户裁定（只读索引优先、一次性补齐全、按进度持续推进）；RUL plate-authority §二（声明与索引分开）之延伸。
