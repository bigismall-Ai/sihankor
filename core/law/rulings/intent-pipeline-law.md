# 意图管线法入册（2026-11-11 用户签准）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效。

## 一、授权原话

用户 2026-11-11 会话：「同意签、清理，并且再跑一次。」

## 二、入册三条款

- **域界（domain-boundary）**：本地判官只判「卡片类」输入（卡协议：root／child 卡、
  covers 要点、faces 承接面、claims 闭集）；通用自然语言意图一律走云端大模型端口；
  判官不得越界判，也不得把「判不了」伪装成「判过」。
- **预算（budget）**：单案 120,000 token、每月 3,000,000 token、单次调用 150,000 token；
  计数口径＝上游 readings.tokens（含重试）；超限先拒后账，拒绝不写 external.called、不落半棵树。
- **失败关闭（fail-closed）**：收表三闸（format／coverage／contradiction）不过即打回，
  最多重问 2 次；用尽仍不过或上游不可用/结构不合 → ok=false＋闭集 reason；
  禁止空树、半树或「看起来成功」的默认树。

## 三、执法面与消费者

- 消费者：`runtime/sihruntime/intentpipe/**`（加载即验、失败关闭）；
- 第 2 条的单案上限由 `intent_decompose` 调用处按本件取值（与 gateway 预算闸同口径）；
- 判官（ONNX C7/bo4000）本轮未接线；接时必须按第 1 条限域，且不得判通用意图。

## 四、未决

- 月度上限的执法位（现无月度账）——挂候办，落码前以单案上限为准；
- 判官接线与域界执法面的具体落位——候后续批。

来源：用户 2026-11-11 会话签准（"同意签、清理，并且再跑一次"）；法源件 core/law/intent-pipeline-law.toml；执法面 runtime/sihruntime/intentpipe/**。
