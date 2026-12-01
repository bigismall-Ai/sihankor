# 上下文四臂真实实验报告（rev3，2026-12-02）

## 一句话结论

**投影臂 A 仍是唯一可保留的默认候选；检索臂 B、增量臂 C 跨端口方向不稳，不得替换 A。直塞臂 D 的负例在 80/80 格复现，证明“全量硬塞＋无背压”不是更优解。**

本实验只回答“同一批任务、同一 240 token 预算下，四种上下文来源谁更稳”，不直接证明真实 SWE 能力，也不单独回答“超限时如何保住内容”。

## 有效读数

有效矩阵＝calib 160 格＋holdout 160 格＝320 格；两端口均为 80/80 calib、80/80 holdout，`error_class=ok`，环境错 0。

| 端口 | 阶段 | A 投影 | B 检索 | C 增量 | D 直塞 |
|---|---|---:|---:|---:|---:|
| Qwen3.8-27B | calib | 16/20 = 0.80 | 0/20 = 0.00 | 10/20 = 0.50 | 14/20 = 0.70 |
| Qwen3.8-27B | holdout | 13/20 = 0.65 | 0/20 = 0.00 | 4/20 = 0.20 | 12/20 = 0.60 |
| Qwen3-1.7B | calib | 3/20 = 0.15 | 0/20 = 0.00 | 0/20 = 0.00 | 2/20 = 0.10 |
| Qwen3-1.7B | holdout | 2/20 = 0.10 | 0/20 = 0.00 | 1/20 = 0.05 | 1/20 = 0.05 |

冻结 margin（calib 现算，每端口独立）：

- Qwen3.8-27B：`0.18064212949190014`
- Qwen3-1.7B：`0.1069923755276638`

holdout 非劣裁决：

- Qwen3.8-27B：A 参考臂；B、C 劣后；D 非劣但 D 只是负例对照，不进优选。
- Qwen3-1.7B：A 参考臂；B、C、D 均非劣，但参考臂通过率仅 0.10，margin 0.107 已超过参考率，下界为负，**该端口的非劣判定信息量不足**。
- 跨端口：B、C 均 `unstable`；D `noninferior` 但负例不参与候选优选。

## 负例与停止条件

- D 臂负例：calib 40/40＋holdout 40/40＝**80/80** 同时满足 `overflow=true` 且 `trace_missing=true`。
- 候选臂 A/B/C：有效格全部 `overflow=false`、`budget_violation_count=0`。
- 无效现场均按停止条件归档，未进入质量分母：
  - DeepSeek eco cap2048：正文耗尽，`calib-deepseek-invalid-cap2048.jsonl`。
  - DeepSeek eco cap4096：传输错，`calib-deepseek-invalid-transport.jsonl`。
  - MiniMax cap8192：无效响应，`calib-minimax-invalid-response.jsonl`。
- 所有有效格无超时、无 rate limit、无 transport/server error。

## 成本

- 320 格全部结束；单格上限 900 秒，总预算 288000 秒。
- 四批 `wall_clock_s_sum`：527.138＋483.508＋478.510＋485.119＝1974.275 秒（约 32.9 分钟，格墙钟合计，不等于端到端挂钟）。
- Qwen3.8-27B 使用现有 GPU vLLM；Qwen3-1.7B 使用 siinfer CPU llama.cpp，未新增 GPU 服务。

## 解释边界

1. 本题是合成结构题，只验证装配策略与判卷链，不当作真实仓库能力证明。
2. B 臂是词面 top2 结构夹具，不是生产检索器；B 差不能反推“检索方向无效”，只能证明**当前夹具检索不足以替代投影**。
3. C 臂只补 prev 未暴露材料；C 差说明**在必需材料可能落在早期约束面时，纯增量会漏件**。
4. 小模型端口参考率过低，非劣边际超过参考率，跨端口不稳定是诚实结论，不补跑、不换读数。

## 下一步建议

1. **保留投影臂 A 为默认装配来源**；B/C 不转正。
2. 下一轮单独预注册“投影超限内容保全”实验：同一投影候选面，比较整件丢弃、摘要＋原文指针、分层压缩三臂；本实验 A/B/C 均未超 240，尚不能回答该问题。
3. 内容保全机制有数据后再开工批89聊天入口统一；不要用本实验直接推导新机制。

## 复算物料

- 判据：`PREREG.md` rev3＋`SMOKE.json`。
- 汇总：`RESULTS-holdout.json`。
- 原始读数：siinfer `/srv/siagent/context-four-arm/{calib,holdout}-{qwen,qwen-small}.jsonl`；本机持久副本 `experiments/rigs/context-four-arm-runs/`。
- PIN：`TASKS.sha256` 第一行 `1d94faa3…` 在 calib 前后未变；第二行已按 smoke 重钉。
