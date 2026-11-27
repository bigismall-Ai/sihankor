# 反哺项 FB-003 处置候选（采纳）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、发现

- 法条锚：AGT-17（agent-runtime.toml）原文「没认准不许开工，包线非空、每条验收标来源、已封口」。
- 器械：runtime/tests/test_gate_wiring.py:钉面。
- 审阅档：experiments/exp-sync-manifest-EVIDENCE.md。
- 发现：同步面/清单面以散文住工单与报告、无机械对表，三实锤：①批50 漏 4 件钉面考题（散文清单漏项——gate-wiring 钉面引用 4 件引擎缺席考题，考场机 test_gate_wiring 5/7 红才暴露，后按 HEAD 全量 diff 补传闭口，出处 experiments/rigs/out-b50.md:63-64）；②批㊿ 清单外停机（ONT-03 人签台账机制核实不通，工单步骤 2 前停机候裁，出处 experiments/rigs/_sup-b50/PROGRESS.md:5）；③b51 归并期清单与实收不合（派单 5 件实收 4 件、TLC jar 无 Java 停摆，出处 experiments/rigs/out-b51-merge.md:36）。三例同根：声明面与实况的对表靠人眼，漏项靠远端跑红暴露、不合只能停机。

## 二、候选动作

- 候选动作：同步面声明数据化：对表器落地（批 b58 工程先行——py/sync_manifest.py：git diff --name-only 基线..HEAD × 工单声明清单机械对表，缺件/多件/目标路径机械推导三类红，输出 scp 清单＋逐件 md5 校验清单）＋工单执行段形制候后续批；公式候选（AGT/ONT 族 2–3 条）候后续批按 intake 入册，本批不立公式。
- 兑现口径：数学册批次执行走既有批纪律（修订链＋潮汐重算＋候选面重渲）——本通道不改数学册内容。

## 三、人签面

- 本件候人签发；签发即生效，签发前为草稿。
- agent 永不代裁、永不改数学册（纪律一）。
- 签发后由人跑：python3 py/feedback.py execute FB-003 --ruling feedback-fb-003 --batch <改册批号> 落兑现事件。

来源：反哺通道 FB-003（core/law/feedback-queue.ndjson）；判据住 core/law/feedback-policy.toml。
