# 眼睛端点借 runtime 配置（eye-endpoint）

本件是裁定叙事的冷档；签发即生效；签发人 moc（2026-10-26 会话「这个端点可以换成 runtime 自己的」明令，ZCode 编排代录）。

## 一、判定

- eye-llm-judge 的端点来源改为**先借 runtime 自己的配置约定**：`SIH_BASE_URL / SIH_MODEL / SIH_API_KEY`（run_arm 喂真模型的同一套）；三者之 base/model 未设时，退回 eye-policy.toml [llm] 的兜底 endpoint/model。
- 优先级契约住数据件：[llm] `source_order = "SIH_ENV_then_policy"`（llm.py 只求值）；录音面新增 `endpoint_source`（runtime-env｜policy）溯源。
- 一处配置、两家共用：runtime 实验喂哪个端点，眼睛自动跟哪个；工具间仍零 import（只共享配置约定，不共享代码）。

## 二、实测

env 设（假端点+deepseek-chat）→ source=runtime-env、端点/模型取 env；env 不设 → source=policy、兜底 8220/Q 席。probe 自检过；缺席语义不变（端点不可达照记缺席，probe 不瘫）。

## 三、限度

api_key 只经环境变量、不落政策件；换端点不换眼（铭牌哈希不动，政策哈希随本批变=修订即本裁定）。

来源：2026-10-26 会话用户明令。
