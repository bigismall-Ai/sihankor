# 首飞 · 口述到提交门（GRA-14）

本件是首飞的飞行日志（裁定冷档）。签发即生效；签发人 moc，2026-10-22 会话（用户原话明令，ZCode 代录）。

## 一、用户原话（口述源，逐字）

> 从今往后，这个仓不许有没有签核包的提交。

## 二、航线实录（每步留痕）

| 步 | 事件 | 凭据 |
|---|---|---|
| 1 | 口述入账→誊写员切块 | drafts/ff-draft.toml（草稿，工作件不入册） |
| 2 | 人审（代录）：去时间状语（元数据不入断言）、补词册「签核包」、翻 resolved | 词册 signoff-packet 词条 |
| 3 | 草稿落册 pending | 材料断言 M-102 |
| 4 | 公式经通道入册：干跑 PASS→--write。**首落表达式用 commit 谓词，被符号门抓到与 TID-06 的 commit 函数同词两义——回滚重飞**，改 repo.commit 前缀、换可求值见证 | **GRA-14**（`∀ c . repo.commit(c) → signoff.signed(signoff.packet(c))`，身份 si:1cf5fbce0dc9de05，锚 AX-PAIRING）；回声断言 M-103（通道自动，与口述源 M-102 双锚如实记）；首落身份 si:4e3b22… 与首包 ph:46243f8e… 作废（未提交批内回滚，悬空签事件一行同步摘除，全程本件留痕） |
| 5 | 材料人签（代录）：M-102 转 derived、落点 GRA-14 | material-events.ndjson 事件 3aa9dddb4c5750fc（by moc） |
| 6 | 签核包产出（D1，五件套，重飞版） | ph:1c3030bc121fc3b4（GRA-14.json） |
| 7 | 包人签（代录） | signoffs.ndjson human_signed（by moc，reason 含用户原话，prev 链接续；reason 含用户原话） |
| 8 | 执法面：提交钩子＋第十六道「提交门」＋hooksPath 配置 | py/hooks/pre-commit、py/hookgate.py、core.hooksPath=py/hooks |
| 9 | 本笔提交从 GRA-14 门下过 | 钩子首次执法即本提交 |

## 三、口径与限度

- **两次代录**（材料签、包签）依据＝用户本会话原话明令；代录是记名动作不是匿名签。
- **双锚**：口述源断言（M-102，transcriber 链）与通道回声断言（M-103，intake 链）并存——通道自动落断言是既有行为，口述链是首飞新增深度；两条 disposition=derived、落点同 GRA-14，不合并（合并须另裁）。
- **执法面为快速面**：钩子只跑核签红线（未签包／越权签／包账不符即拦）；全量十五＋一道门照旧走 gates。漏网面（绕钩子的 git commit --no-verify）由提交门在 gates 巡检（在位检查），不冒称不可绕。
- **克隆者须知**：克隆本仓后执行 `git config core.hooksPath py/hooks` 方有执法面（本地配置不入 git），提交门会红着提醒。
- 词册「签核包」与既有「人签」为近邻不同概念（包／动作），并存；查重候下批清册。

## 四、首飞判定

全链（口述→誊写→人签→通道→签核包→人签→执法→提交）首次真实跑通；本笔提交即首件的入账凭据。

来源：2026-10-22 会话用户原话（首飞口述源），ZCode 编排代录。
