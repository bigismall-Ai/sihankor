# 反哺项 FB-002 处置裁定（已签发·另立单卷）

本件是裁定叙事的冷档；法源件只留裁定指针。已于 2026-11-19 由用户终裁并签发（选 b 另立单卷）。

## 一、发现

- 法条锚：MEM-02（memory.toml）原文「count(calibration_set) ≤ K ∧ eviction_order = argmin_value(calibration_set)」。
- 器械：runtime/sihruntime/devices.py:_memory_compact。
- 审阅档：experiments/exp-memory-law-REPORT.md。
- 发现：记忆机关的容量淘汰无差别作用于全部记忆（excess = max(0, before - MEMORY_CAPACITY)，before 含教训／锚点／已否类），与 MEM-02（上限只作用于用途=calibration 类）＋MEM-05（审计与控制律恒值类不可淘汰）正面冲突：审计台账类数据会被容量淘汰静默丢掉，违反缺陷库／FMEA／履历本永记的蓝本口径。实现已按法修正（淘汰作用域收窄为校准类、恒值类豁免、越限如实报），本项走 FB 通道留痕，候人裁是否另立裁定固化该修正。

## 二、候选动作

- 用户裁定（2026-11-19，原话「b) 另立单卷」）：**选 b——本次「法纠工程偏」（容量淘汰作用域收窄的实现修正）单独立卷**，即本件；不并入 RUL memory-law。本卷确立判例：实现与在册法条正面冲突时，以法为准修正实现，修正走本通道留痕、单独立卷固化。
- 兑现口径：数学册批次执行走既有批纪律（修订链＋潮汐重算＋候选面重渲）——本通道不改数学册内容。

## 三、人签面

- 已签发。签发人：moc（用户批准「b) 另立单卷」，ZCode 编排代录，2026-11-19）。
- agent 永不代裁、永不改数学册（纪律一）。
- 签发后由人跑：python3 py/feedback.py execute FB-002 --ruling feedback-fb-002 --batch <改册批号> 落兑现事件。

来源：反哺通道 FB-002（core/law/feedback-queue.ndjson）；判据住 core/law/feedback-policy.toml。
