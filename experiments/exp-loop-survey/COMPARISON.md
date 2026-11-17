# 循环模式调研批〇 · 横比表（六仓 × 六问 ＋ 基线兼容性）

> 基线滤镜（定死）：**我们是 ctx-first**（状态住本体／每轮重装配＝热面证据＋冷面指针／循环单位＝节点过闸「验收命令判过」／漂移靠机构不靠对话记忆）；**他们疑似 chat-first**（状态住对话历史／每轮滚雪球继承／循环单位＝对话轮次）。
> 每格写法：**结论（出处 file:line）｜基线归位**。
> 卡源：`experiments/exp-loop-survey/{opencode,zcode,mcode,pi-agent,raven,deepseek-harness}.md`；外部仓只读，路径相对各 vendor 仓根。

---

## 一、六仓身份与取件级别

| 仓 | 地址 | license | clone hash | 取件级别（①–⑥） |
|---|---|---|---|---|
| opencode | github.com/sst/opencode | MIT | `a0777f3…` | 源码抽样 ×6（runner/ 全 8 文件精读） |
| zcode | github.com/zai-org/ZCode | Apache-2.0 | `fec97590…` | 源码抽样 ×6（只调 `apps/zcode-cli`） |
| mcode | github.com/MiniMax-AI/minimax-code | MIT | `3c211638…` | 源码抽样 ×6（`agent-core`＋`agent-modules`） |
| deepseek-harness | github.com/deepseek-ai/deepseek-harness | MIT | `39163dd3…` | 源码抽样 ×6（主循环 751 行精读） |
| pi-agent | github.com/badlogic/pi-mono | MIT | `1f6f319b…` | 源码抽样 ×6（`packages/agent` 全文精读） |
| raven | github.com/EverMind-AI/Raven | Apache-2.0 | `dc35a050…` | 源码抽样 ×6（`agent/loop/` 16 文件） |

**零缺席**（考题②未触发）；两处传输事故已如实记名（opencode SSL 一次、pi-agent HEAD 破损一次），处置均为原地重试、未换替代仓。

---

## 二、六问横比矩阵

### ① 主循环骨架

| 仓 | 骨架 | 出处 | 基线归位 |
|---|---|---|---|
| opencode | 三层嵌套：drain→advanceToStep→runStep | `packages/core/src/session/runner/llm.ts:216` / `:84` / `:249` | 底子无关纯机制 |
| zcode | 单层 model-roundtrip 环＋独立 Turn Machine | `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:71`；`apps/zcode-cli/packages/core/src/agent/turn-machine.ts:39` | 底子无关纯机制 |
| mcode | 外壳（turn wrapper）＋内环＝pi-agent-core 的 Agent（**仓内 vendored 于 `third_party/pi-mono/`**，为较早快照） | `packages/agent-core/src/pi-turn-runner/agent.ts:157`；`packages/agent-core/package.json:73`；`third_party/pi-mono/packages/agent/src/agent-loop.ts:186`/`:190` | 底子无关纯机制 |
| deepseek-harness | 三层嵌套 driver→turn→step→attempt | `packages/core/agent-loop/src/agent.ts:276` / `:350` / `:450` | 底子无关纯机制 |
| pi-agent | 两层嵌套：外层 follow-up／内层工具轮 | `packages/agent/src/agent-loop.ts:188` / `:192` | 底子无关纯机制 |
| raven | 单层 `while iteration < iteration_cap` | `raven/agent/loop/turn_path.py:1419` | 底子无关纯机制 |

**共识**：六家**全部**把「环」与「轮」分层（执行环 vs 轮次边界），**没有一家把「评估环」做成独立于执行环的第二个循环**——评估一律是执行环内的一次判定或外部回调。

### ② 打回/重试

| 仓 | 判定权在谁 | 带进下一轮的东西 | 出处 | 基线归位 |
|---|---|---|---|---|
| opencode | 机械策略＋插件钩子 | 失败那次换新 assistant 消息重发 | `runner/retry.ts:48`；`runner/llm.ts:344` | 纯机制 |
| zcode | 执行环（流忙重试）＋压实器（3 次）＋目标裁判（不通过即续跑） | 重发同一份输入 | `runtime/methods/turn-model-step.ts:383`；`runtime/methods/compact-active.ts:795`；`runtime/methods/target-completion-verification.ts:62` | 纯机制／部分 ctx-first |
| mcode | 框架（物理重试 5 次）＋hook 恢复重发 | 失败响应已移出 transcript，重发从同一 transcript 继续 | `agent-core/src/pi-turn-runner/llm-retry.ts:46`、`:206`；`agent-core/src/pi-turn-runner/agent.ts:135` | 纯机制 |
| deepseek-harness | 全部在 waterfall 监听器 | 同 step 复用同一份装配，不重跑准入 | `packages/core/agent/src/runtime-types.ts:139`、`:149` | 纯机制 |
| pi-agent | 宿主（`maxRetries`）＋工具批次 terminate 位 | 恢复性失败**持久化**从模型上下文抹除（会话树上的上下文编辑） | `coding-agent/src/core/agent-session.ts:1272`、`:1336`；`packages/agent/src/agent-loop.ts:281` | 纯机制（面 C 值得当范本） |
| raven | 循环内守卫阶梯 | 提醒 → **拒绝执行该工具调用** → 停轮 | `agent/loop/no_progress.py:258`、`:280` | 纯机制 |

**共识**：**六家全部把「打回判定权」从循环里外移**（插件/钩子/守卫/策略对象），循环本身只执行。**独有**：raven 是唯一一家能「拒绝执行工具调用」并把拒绝次数用尽升级为停轮的（`raven/agent/loop/no_progress.py:280`）。

### ③ 停机判据（主菜）

| 仓 | 判据清单（几类） | 关键出处 | 基线归位 |
|---|---|---|---|
| opencode | ①模型不再调工具 ②`agent.info.steps` 步数上限（触顶**不禁停**，禁工具逼写总结）③输出截断连 3 次 ④权限 ask 人工（无人则 fail-closed deny）⑤上下文超阈压实 ⑥压实/溢出失败 ⑦inbox 空 ⑧Location 关闭 ⑨人工取消 | `runner/step.ts:330`；`runner/llm.ts:261`＋`runner/max-steps.ts:1`；`runner/llm.ts:364`；`permission.ts:222` | **chat-first（包袱）** |
| zcode | ①break 出口 ②自动化创建上限 ③Stop hook 要求继续 ④总 token 预算 15,000,000（**提醒式非硬停**）⑤连续快速回填熔断 ⑥上下文超限压实 ⑦**目标完成裁判**（不通过即续跑）⑧turn 中止 | `runtime/methods/turn-loop.ts:264`；`runtime/methods/turn-stop.ts:186`、`:212`；`context/total-tokens.ts:2`；`runtime/methods/turn-loop-state.ts:25` | **chat-first（裁判层部分 ctx-first）** |
| mcode | ①回合三态 completed/aborted/failed ②宿主步数上限 `maxSteps` ③**目标状态机**（complete/blocked/budget_limited/usage_limited 停续跑）④token 预算原子翻转 ⑤**独立子代理裁判**（PASS/FAIL/PARTIAL，不通过不完成）⑥失控守卫 runaway-guard | `agent-core/src/event-bridge/types.ts:90`；`tui/src/application/run-coordinator.ts:274`；`agent-modules/goal/src/types.ts:45`、`:22`；`agent-modules/goal/src/verification/subagent.ts:67`–`:70` | **ctx-first（部分）** |
| deepseek-harness | ①模型不再调工具 ②模型自报 complete ③max-tokens（跨 step 粘性）④准入 reject ⑤轮数上限 `maxGoalRounds` ⑥连续 blocked 阈值 ⑦子代未静默推迟 ⑧连续唤醒预算 ⑨工具超时 ⑩上下文压力阈值 ⑪人工审批 ⑫人工取消（**无全局 token/金额预算**） | `packages/core/agent-loop/src/agent.ts:593`、`:590`、`:355`；`packages/goal/goal-round-driver/src/index.ts:182`、`:136` | **chat-first（包袱）** |
| pi-agent | ①流 error/aborted ②工具批次 terminate ③宿主裁决 end ④无工具调用且无待处理消息 ⑤重试上限 ⑥上下文超阈压实（**核心环无轮数上限**） | `packages/agent/src/agent-loop.ts:254`、`:281`、`:298`、`:326`；`coding-agent/src/core/agent-session.ts:1272` | **chat-first（包袱）** |
| raven | ①迭代上限 40 ②墙钟预算（hook 写、缺省无界）③无进展拒绝用尽停轮 ④空回复恢复 ⑤死路检测 ⑥ask_user 人工 ⑦子代理上限 15 ⑧并发/时频上限 | `agent/loop/bundles.py:77`；`agent/loop/turn_path.py:1425`；`agent/loop/no_progress.py:280`；`agent/subagent/backends/raven_loop.py:222` | **chat-first（判据可抄、闸不可抄）** |

**共识 A（≥3 家）**：**「轮数/步数上限」是行业标配**——raven 40（`agent/loop/bundles.py:77`）、opencode `agent.info.steps`（`runner/llm.ts:261`）、mcode `maxSteps`（`tui/src/application/run-coordinator.ts:274`）、zcode 子代理 4（`runtime/methods/subagent.ts:340`）、pi-agent durable 层 `maxTurns`（`packages/durable/src/harness/generation.ts:1297`）、dsh `maxGoalRounds`（`packages/goal/goal-round-driver/src/index.ts:182`）——**六家全有，只是层级不同**。
**共识 B（≥3 家）**：**「完成」默认＝模型自己说完成**，六家**没有一家**把「验收命令跑绿」做成默认停机面（唯一接近的是 zcode/mcode 的 **LLM 子代理裁判**，裁判本体仍是模型）。
**缺口**：全局 token/金额预算停机，只有 zcode 有（15,000,000，`context/total-tokens.ts:2`）且是**提醒式**；dsh 明确反证「Round cap, not resource budget」（`packages/goal/goal-round-driver/README.md:128`）。

### ④ 失败信息进下轮

| 仓 | 策略 | 出处 |
|---|---|---|
| opencode | 工具失败→error 结果进下轮；流失败只留已跑结果；模型请求失败**不喂回模型** | `runner/to-llm-message.ts:130`、`:149`；`runner/llm.ts:344` |
| zcode | 工具结果/错误原样进历史；压实保留段；重发同一份输入 | `agent/message-history.ts:606`；`agent/compact-session.ts:23`；`runtime/methods/turn-loop.ts:112` |
| mcode | 孤儿工具结果出站剔除；失败响应移出 transcript 后重发 | `agent-core/src/pi-turn-runner/agent.ts:41`、`:135` |
| deepseek-harness | 模型请求失败**只留日志不进模型**；工具失败进下轮；重复调用压成一条提醒 | `packages/core/agent-loop/src/agent.ts:533`、`:588` |
| pi-agent | 工具失败→error 结果；截断消息全部工具判失败要求重发；**恢复性失败持久化抹出模型上下文（留证）** | `packages/agent/src/agent-loop.ts:502`、`:488`；`coding-agent/src/core/agent-session.ts:1308`–`:1341` |
| raven | 工具结果进历史；老载荷留档、上下文只留占位 | `agent/context/builder.py:236`；`agent/window/shrink.py:78`、`:89` |

**共识（4/6 家）**：「**模型请求失败不进下一轮模型上下文，只留证**」——opencode、mcode、pi-agent、dsh 四家都这么做（opencode `runner/llm.ts:344`；mcode `agent.ts:135`；pi-agent `agent-session.ts:1308`；dsh `agent.ts:533`）。这是**六家里与 ctx-first 最同向的一条共识**。

### ⑤ 长程支撑

| 仓 | 检查点 | 恢复 | 子任务 | 上下文压缩 |
|---|---|---|---|---|
| opencode | 每步落库＋崩溃后孤儿补写（`runner/llm.ts:389`、`:419`） | `session/session.ts:326` | 子会话**新上下文**（`tool/plugin/subagent.ts:55`） | 自动压实（`schema/config/compaction.ts:16`） |
| zcode | 压实 part 同事务落盘（`agent/compact-session.ts:14`） | resume/fork/compact 四种起点（`runtime/methods/hooks.ts:22`） | 子代理（`runtime/methods/subagent.ts:340`）＋动态 workflow | 微压实＋自动压实（`runtime/methods/turn-loop.ts:144`、`:153`） |
| mcode | 目标 store＋乐观并发（`agent-modules/goal/src/store-port.ts:240`、`:38`） | 子代理续跑（`agent-modules/goal/src/verification/subagent.ts:113`） | 子代理（带 maxTurns） | 压实摘要入史（`agent-modules/context-manager/src/manager.ts:513`） |
| deepseek-harness | flush 点位（`packages/session/session-checkpoint-policy/src/index.ts:79`） | 冷读续跑（`packages/core/agent-loop/src/index.ts:800`） | 子代理树（`packages/subagent/subagent/README.md:49`） | 压实（`packages/compaction/compaction/src/index.ts:119`） |
| pi-agent | 条目树＋leaf 指针（`coding-agent/src/core/session-manager.ts:987`） | 换会话文件（`:1032`） | 分支会话＋分支摘要 | 压实（`coding-agent/src/core/compaction/compaction.ts:122`） |
| raven | **按回合 git 提交**（`agent/loop/checkpoint.py:423`） | 会话重放 | 子代理 DAG（`agent/subagent/dag_runner.py`） | 压实＋窗口瘦身（`agent/window/shrink.py:89`） |

**共识（6/6）**：**长程支撑四件（检查点／恢复／子任务分解／上下文压缩）六家全齐**——这是六问里唯一「六家无一例外」的问。

### ⑥ 上下文装配

| 仓 | 每轮上下文 | 基线归位 | 关键出处 |
|---|---|---|---|
| opencode | 全量继承（自最近一次压实后） | **chat-first** | `session/history.ts:196`–`:224`；`session/model-request.ts:128` |
| zcode | 全量 entries 投影 | **chat-first** | `runtime/methods/turn-loop.ts:190`–`:197` |
| mcode | 全量累积＋一条 `compactionSummary` | **chat-first** | `agent-modules/context-manager/src/manager.ts:220`–`:265`、`:513` |
| deepseek-harness | 全量派生历史（重装配只覆盖 system/runtime-context 层） | **chat-first** | `packages/core/agent-loop/src/agent.ts:734`；`packages/core/session/src/index.ts:1079` |
| pi-agent | 全量累积（重装配钩子在宿主手里） | **chat-first** | `packages/agent/src/agent-loop.ts:223`、`:284`、`:195`、`:399` |
| raven | 全量历史＋system 现拼 | **chat-first** | `agent/context/builder.py:167`、`:55` |

**结论（关键问）**：**基线假设「他们疑似 chat-first」在消息体层六家全部证实**——**没有一家做「每轮重装配＝热面证据＋冷面指针」的完整纪律**。冷面机制六家都有，但**长在载荷/系统提示层，不在消息体层**（opencode 压实摘要、zcode 系统提醒附件、mcode `compactionSummary`、dsh runtime-context 快照、pi-agent 分支摘要、raven 窗口占位）。

---

## 三、基线兼容性横比（六仓 × 六问归位）

| 仓 | ①骨架 | ②打回/重试 | ③停机判据 | ④失败信息 | ⑤长程 | ⑥装配 |
|---|---|---|---|---|---|---|
| opencode | 纯机制 | 纯机制 | **包袱** | 纯机制 | 纯机制（子会话新上下文可抄） | **包袱** |
| zcode | 纯机制 | 纯机制／部分 ctx-first | **包袱**（裁判层可改造后抄） | 纯机制 | 纯机制 | **包袱** |
| mcode | 纯机制 | 纯机制 | **部分可抄**（形状抄、本体不抄） | 纯机制 | 纯机制 | **包袱** |
| deepseek-harness | 纯机制 | 纯机制 | **包袱** | 纯机制 | 纯机制 | **包袱** |
| pi-agent | 纯机制 | 纯机制（面 C 可当范本） | **包袱** | 纯机制 | 纯机制 | **包袱** |
| raven | 纯机制 | 纯机制（闸的判据要换源） | **部分可抄** | 纯机制 | 纯机制（转录留档可抄） | **包袱** |

**横比总判**：**六仓在「机制层」几乎全可移植（①②④⑤），在「判据层＋装配层」几乎全带包袱（③⑥）**。这正是 ctx-first 滤镜的用处：不是「人家都怎么做」，而是「**哪些格子能搬、哪些格子搬了会引漂**」。

---

## 四、一页纸结论（喂给打回迭代循环立法批）

1. **六家全 chat-first 消息体**（⑥ 无一例外）——「每轮全量继承对话史」是行业默认，**我们的 ctx-first 是少数派**，这本身是纪律资产，不必为「像业界」而改。
2. **轮数上限是共识（6/6）**，但**层级不同**（内核轮次／宿主步数／子代理轮数）；我们缺的是「**哪一层该有上限、上限耗尽后干什么**」的制度化答案。
3. **「完成」＝模型自报是行业默认（6/6）**；最接近我们「验收命令判过」的是 **zcode/mcode 的独立裁判子代理**——但裁判本体仍是模型，且 **zcode 的裁判是 fail-open**（`apps/zcode-cli/packages/contracts/src/tools/target.ts:293`），**与我们的 fail-closed 相反**。
4. **「模型请求失败不进下一轮上下文，只留证」已是共识（4/6）**——这条可直接背书我们的「失败证据留档、对话面不自愈」。
5. **长程四件套 6/6 齐全**——「长程支撑」在业界不是缺口，**缺的是「状态住本体、账与对话分离」**（pi-agent 的条目树投影、mcode 的目标 store、raven 的转录留档三家最接近）。
6. **六家里没有一个把「验收命令跑绿」当默认停机面**——我们的 AGT-21~23 若把它立成硬判据，是**领先而非跟风**，且必须自己承担「谁来跑、判据是什么、耗尽后怎么办」三问。
