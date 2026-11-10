# 工单批立法：AGT-17~20 随件入册＋工单政策立制（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、随件入册四式

- AGT-17 工单闭集：开工吃的必须是认准态意图假设的验收包线封口快照（来源假设在认准态、包线非空、每条验收带来源标记、已封口）；语义上游 INT-02＋INT-18。
- AGT-18 封口即冻结：跑批全程工单快照哈希须等于封口哈希，对不上即作废；词项面一律 wo. 前缀（sealed 已被 AGT-15 铭牌面用，避撞）。
- AGT-19 验收即心跳：会话做完的唯一有效说法是包线验收命令对交付物判过，干活方自报完成不算；语义上游 EVI-02。
- AGT-20 失败留证：验收不过的批次账上必留哪条命令、什么输出的事件引用，只存引用不存正文；语义上游 EVI-03。

## 二、工单政策立制

- core/law/workorder-policy.toml 立三闭集：包线快照字段（source_hyp／kappa_at_seal／accept_cmds／output_schema／sealed_hash 恰五格）、来源标记（user／compiled／llm-proposed:human-confirmed）、事件词表扩员（workorder.sealed／workorder.voided／batch.judged，verdict 三值照 EVI-01）。
- 执法面未落码（本批只立法面）；消费者落码时加载即验、失败关闭——按「每法有消费者」红线索候办。

## 三、来源标记对齐银标制

- provenance 闭集对齐银标制（2026-11-07 用户裁定）：标准答案可由 LLM 起草但须逐条标记出处，llm-proposed 须人确认后才入包线。

来源：2026-11-10 工单批立法面（分支 law/workorder-roundtable；语义主编排定稿、用户已批；人签与终签留用户；签发人与日期见提交信息）。
