# 循环模式调研批〇 · 锚点报告（三清单）

> **本件不写法条**（数学册零触碰）：只给「外部实证面」的清单与归位，供打回迭代循环立法批（AGT-21~23）当素材。
> **每条「建议采纳」必须带基线归位**（①长在哪个底子 ②纯机制可移植 or 包袱）——缺归位的条目一律退回。
> 证据出处：`experiments/exp-loop-survey/*.md` 各卡；file:line 相对各 vendor 仓根。

---

## 清单一 · 共识模式（≥3 家都有＝业界共识锚点）

### A1 ★ 轮数/步数上限是标配 —— 点名：六家全有（分层不同）

| 仓 | 形态 | 出处 |
|---|---|---|
| raven | 迭代上限 **40**（TurnPolicy 默认） | `raven/agent/loop/bundles.py:77` |
| opencode | agent 配置 `steps` 步数上限 | `packages/core/src/session/runner/llm.ts:261`；`packages/schema/src/agent.ts:33` |
| mcode | 宿主层 `maxSteps`（`--max-steps`） | `packages/tui/src/application/run-coordinator.ts:274`；`packages/code-sdk/src/args.ts:50` |
| zcode | 子代理默认 **4** 轮 | `apps/zcode-cli/packages/core/src/runtime/methods/subagent.ts:340` |
| pi-agent | durable 层 `maxTurns`（触顶→`turn_limit`） | `packages/durable/src/harness/generation.ts:1297` |
| dsh | 目标轮次上限 `maxGoalRounds` | `packages/goal/goal-round-driver/src/index.ts:182` |

- **基线归位**：底子无关纯机制（计数停机不预设状态住在哪）。
- **建议采纳？** **采纳「有上限」这个事实，不采纳任何一家的上限归属**——我们缺的是制度答案：**上限归哪一层（轮/步/子任务）、耗尽后算什么（失败？待裁？）、耗尽这一事实写不写进账**。raven 的分层值得抄（内核 40／子代理 15），zcode 的「上限命中后只准再跑一轮纯文本、跳过会再触发模型的 hook」也值得抄（`apps/zcode-cli/packages/core/src/runtime/methods/turn-stop.ts:186`–`:197`）。
- **红队预备**：我们的 AGT-22 若只立一个「轮数上限」，必被问「上限是谁的、父子如何分账」。

### A2 ★ 「模型请求失败不进下一轮模型上下文，只留证」 —— 点名：opencode、mcode、pi-agent、dsh（4 家）

| 仓 | 做法 | 出处 |
|---|---|---|
| opencode | 重试另起新 assistant 消息，失败那次的半截输出不进下一轮请求体 | `packages/core/src/session/runner/llm.ts:344` |
| mcode | hook 恢复的失败响应已移出 transcript，重发从同一 transcript 继续 | `packages/agent-core/src/pi-turn-runner/agent.ts:135`–`:138` |
| pi-agent | 恢复性失败**持久化**从模型上下文抹除（会话树上的上下文编辑，证据仍在账里） | `packages/coding-agent/src/core/agent-session.ts:1308`–`:1341` |
| dsh | 失败尝试落成 `assistant/attempt`，不挂 `surfaceOp: 'append'`，不进派生历史 | `packages/core/agent-loop/src/agent.ts:533` |

- **基线归位**：底子无关纯机制（携带策略与基线正交）。
- **建议采纳？** **采纳，并加一条他们都没有的**：pi-agent 是「**持久化编辑**」（会话树上一条可重放的删除记录，`agent-session.ts:1336`），其余三家是「**临时丢弃**」。我们要的是 pi-agent 那种：**失败证据在账里留痕（只增不减）、模型面看不到**——这与我们的「冷面只增不减」纪律同构，且比 dsh/opencode 的临时丢弃更贴 ctx-first。

### A3 ★ 长程支撑四件套齐全（检查点／恢复／子任务分解／上下文压缩） —— 点名：六家全有

| 仓 | 检查点 | 恢复 | 子任务 | 压缩 |
|---|---|---|---|---|
| opencode | `runner/llm.ts:389`、`:419` | `session/session.ts:326` | `tool/plugin/subagent.ts:52` | `schema/config/compaction.ts:16` |
| zcode | `agent/compact-session.ts:14` | `runtime/methods/hooks.ts:22` | `runtime/methods/subagent.ts:340` | `runtime/methods/turn-loop.ts:144`、`:153` |
| mcode | `agent-modules/goal/src/store-port.ts:240` | `agent-modules/goal/src/verification/subagent.ts:113` | 子代理（带 maxTurns） | `agent-modules/context-manager/src/manager.ts:513` |
| dsh | `packages/session/session-checkpoint-policy/src/index.ts:79` | `packages/core/agent-loop/src/index.ts:800` | `packages/subagent/subagent/README.md:49` | `packages/compaction/compaction/src/index.ts:119` |
| pi-agent | `coding-agent/src/core/session-manager.ts:987` | `:1032` | 分支会话＋分支摘要 | `coding-agent/src/core/compaction/compaction.ts:122` |
| raven | `agent/loop/checkpoint.py:423` | 会话重放 | `agent/subagent/dag_runner.py` | `agent/window/shrink.py:89` |

- **基线归位**：底子无关纯机制（骨架层）。
- **建议采纳？** **不采纳「长程＝能力清单」这个框架**。六家把「长程」当**功能补齐清单**，我们要的问法不同：**状态住本体、账与对话分离、恢复后残留工作显式收口**。真正的差别在下一条 A4。

### A4 ★ 长程的真正分歧点：**状态住在本体还是住在对话**

| 仓 | 状态住哪 | 出处 | 基线归位 |
|---|---|---|---|
| pi-agent | **条目树**，模型上下文是树的投影 | `coding-agent/src/core/session-manager.ts:987`–`:989`、`:544`–`:551` | ctx-first（部分） |
| mcode | **目标 store**（乐观并发契约），模型只能经工具读写 | `agent-modules/goal/src/store-port.ts:240`、`:38`–`:50`；`agent-modules/goal/src/tool-defs.ts:23`、`:49` | ctx-first（部分） |
| raven | **转录留档**，上下文只留占位指针 | `raven/agent/window/shrink.py:78`、`:89` | ctx-first（部分） |
| opencode / zcode / dsh | 状态在会话日志/条目里，但**消息面仍全量继承** | `packages/core/src/session/history.ts:196`–`:224`；`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:190` | chat-first |

- **基线归位**：这是**六家里唯一一条三家对三家**的分歧线，且分歧点恰好就是我们的基线。
- **建议采纳？** **采纳 pi-agent/mcode/raven 三家的做法**（账是账、上下文是账的投影），但**不采纳「账＝会话消息树」这个具体形态**——pi-agent 的树是消息条目构成的，形状上仍像对话；我们要的是**独立于对话的证据集/账本**。

### A5 ★ 压实/上下文压缩是共识 —— 点名：六家全有

| 仓 | 形态 | 出处 |
|---|---|---|
| opencode | 阈值式自动压实（`buffer` 留余量） | `packages/schema/src/config/compaction.ts:16`–`:27` |
| zcode | 微压实＋自动压实＋手动压实 | `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:144`、`:153` |
| mcode | 压实摘要作独立角色消息入史 | `packages/agent-modules/context-manager/src/manager.ts:513` |
| dsh | 压实引擎＋阈值配置 | `packages/compaction/compaction-basic/src/config.ts:78` |
| pi-agent | 压实（`reserveTokens`/`keepRecentTokens`） | `packages/coding-agent/src/core/compaction/compaction.ts:122`–`:129` |
| raven | 压实＋窗口瘦身＋图片降级 | `raven/agent/window/shrink.py:89`、`:145` |

- **基线归位**：底子无关纯机制。
- **建议采纳？** **采纳机制（压实即「老面换摘要」），不采纳「摘要躺在对话历史里」**。他们的摘要最终都成了对话里的一条消息；我们的冷面指针应当是**账里的路标**，不是历史里的一条自然语言。

### A6 ★ 「打回判定权外移」是共识 —— 点名：六家全有

| 仓 | 接缝形态 | 出处 |
|---|---|---|
| opencode | 插件钩子可改判重试 | `packages/core/src/session/runner/retry.ts:48` |
| zcode | 压实器/流恢复器/目标裁判分层判定 | `apps/zcode-cli/packages/core/src/runtime/methods/compact-active.ts:795` |
| mcode | 钩子矩阵（before/after LLM、before/after tool） | `packages/agent-core/src/pi-turn-runner/turn.ts:237`–`:247` |
| dsh | waterfall 接缝（`PreStepDecision`/`RequestErrorAction`） | `packages/core/agent/src/runtime-types.ts:139`、`:149` |
| pi-agent | `finishTurn`/`prepareNextTurn` 宿主回调 | `packages/agent/src/agent-loop.ts:295`、`:195` |
| raven | 守卫对象（NoProgressGuard/FailureStreak） | `raven/agent/loop/no_progress.py:204`、`:258` |

- **基线归位**：底子无关纯机制（接缝与基线正交）。
- **建议采纳？** **采纳「循环只执行、判定权在外部机构」这条纪律**——这正是我们「节点过闸」的机构化方向。但**判定源必须换**：他们判的是「模型是否还在调工具／调用是否重复」，我们要判的是「**验收命令是否跑绿**」。

---

## 清单二 · 独门模式（进立法批红队攻击清单）

> 格式：**谁的独门 ｜ 我们没有 ｜ 缺口是什么 ｜ 它会怎么打我们的 AGT-21~23**

### R1 ★ zcode：独立目标完成裁判（且 **fail-open**）
- 出处：`apps/zcode-cli/packages/core/src/runtime/methods/target-completion-verification.ts:41`、`:62`、`:69`–`:74`；解析 `apps/zcode-cli/packages/contracts/src/tools/target.ts:289`、`:301`。
- 独门点：**裁判是独立的一次模型调用**，判决对象是「目标是否达成」；未通过 → 自动续跑（`apps/zcode-cli/packages/core/src/runtime/methods/target-continuation-loop.ts:50`）。
- 我们没有：**「完成」只有一个定义＝验收命令判过**；我们**没有第二个独立裁判**。
- 缺口：zcode 的裁判**坏输出即放行**（`apps/zcode-cli/packages/contracts/src/tools/target.ts:293`–`:298`：「按产品语义 fail-open，避免已经交付的 goal 被格式错误卡在继续迭代」）——**与我们的 fail-closed 相反**。
- 红队攻击句：**「你们的验收命令判过＝一个 LLM 裁判说 pass；zcode 连裁判坏掉都放行；凭什么你们的更真？」**
- 答法素材：zcode 裁判本体仍是模型（不是命令），我们的是**命令**；我们 fail-closed（裁判/命令异常即红），zcode fail-open。
- **基线归位**：形状（独立裁判独立于执行环）＝底子无关纯机制；裁判本体＝chat-first 味；**fail-open 与基线反向**。→ **采纳须改造**：取形状、弃语义（改 fail-closed、判据换成验收命令）。

### R2 ★ mcode：目标状态机 ＋ 预算原子翻转 ＋ 乐观并发契约
- 出处：`packages/agent-modules/goal/src/types.ts:45`（状态集）、`:22`–`:23`（`tokensUsed + delta >= tokenBudget` 原子翻转）、`packages/agent-modules/goal/src/store-port.ts:38`–`:50`（**模型的状态写入不得自行完成目标**）、`:240`–`:241`（未完成目标存在时 create 必须抛错）。
- 独门点：目标是一等公民，有状态机、有终局集、有预算、有**并发控制**（`expected_goal_id`/`expected_updated_at`）。
- 我们没有：我们的目标在裁定/账本里，但**没有「模型写状态」与「宿主结算状态」的分权契约**（mcode 明确：模型的 status 写入不得完成目标）。
- 缺口：**打回迭代循环里，谁有权写「这单做完了」**——mcode 答得很硬（模型只能提议，宿主结算）。
- 红队攻击句：**「模型自己 update_goal 就能把自己标成完成，你们的闸门在哪？」**
- **基线归位**：ctx-first（状态住 store、不住对话）；状态机＋乐观并发契约＝底子无关纯机制。→ **纯机制可移植**，且是 AGT-21「谁有权写完成」最硬的外部背书。

### R3 ★ mcode：裁判子代理只能返回**不可信文本**
- 出处：`packages/agent-modules/goal/src/verification/subagent.ts:67`–`:70`：「The child can only return untrusted text; this boundary maps its verdict onto the Goal verdict domain and **leaves every Goal transition to host settlement**.」
- 独门点：**裁判输出被明确定义为不可信数据**，跨过边界要过一道「不可信→可信」的映射，且目标状态转移留给宿主。
- 我们没有：我们的验收命令**返回码**天然可信（命令跑绿就是跑绿），但**若未来引入 LLM 裁判，必须有这条边界**。
- 缺口：这是 mcode 比 zcode 强的地方（zcode 直接把 verifier 的 `passed` 当权威，`:301`）。
- 红队攻击句：**「你们要引入模型裁判时，谁保证裁判不自己给自己发绿卡？」**
- **基线归位**：底子无关纯机制（不可信输出→宿主结算的边界与状态住哪无关）。→ **纯机制可移植**，建议直接采纳为「LLM 裁判不可信」纪律。

### R4 ★ raven：无进展守卫的三级阶梯（nudge → **拒绝执行** → 停轮）
- 出处：`raven/agent/loop/no_progress.py:22`–`:23`（阶梯定义）、`:258`（`check`）、`:280`（拒绝次数用尽）、`:113`–`:116`（拒绝话术含「还剩几次」）；阈值 `raven/agent/loop/main.py:109`（8）、`:116`（2）、`:124`（12）、`:132`（3）。
- 独门点：**六家里唯一能「拒绝执行工具调用」的一档**——不是提醒、不是重来，是**拦下不让跑**。
- 我们没有：我们的「打回」目前只落在轮次层（退回上一轮），**没有工具调用层的「此路不通，禁行」**。
- 缺口：**同一路反复走**（绕圈、试错打转）在我们这层没有机构化拦截。
- 红队攻击句：**「模型第 8 次调同一个失败命令，你们让它跑到第 40 轮？」**
- 采纳前提：闸的判据换源（重复指纹 → 验收命令未过/已试错路标命中）。
- **基线归位**：底子无关纯机制（拦截机制不预设状态住哪）。→ **纯机制可移植**，但**闸的判据源须换**（重复指纹 → 验收命令未过/已试错路标命中）。

### R5 ★ raven：按回合做 **git 检查点**
- 出处：`raven/agent/loop/checkpoint.py:229`（`CheckpointService`）、`:232`（影子仓 `.raven/shadow.git`）、`:423`（`commit_turn`）。
- 独门点：检查点是**版本控制意义上的**，可 diff、可回看。
- 我们没有：我们有「只追加账」，但**没有「工作区状态按回合留版本」**这一层。
- 缺口：打回迭代时，工作区被改乱了怎么办——没有逐回合的工作区版本。
- **基线归位**：底子无关纯机制（版本控制层）。→ **纯机制可移植**，补我们「工作区无逐回合版本」的缺口。

### R6 ★ raven：老载荷留档、上下文只留占位
- 出处：`raven/agent/window/shrink.py:78`（「record keeps the body itself (see `turn_log`) and this text only ever lives …」）、`:89`（`emergency_shrink` → 占位符）、`:145`（图片降级）。
- 独门点：**账里留全文、模型面只留指路**——这是六家里最接近我们「冷面只增不减」的形状。
- 我们没有：我们的冷面是「路标」，但**大载荷的全文归档与占位替换**没有成制度。
- **基线归位**：ctx-first（部分）——账留全文、模型面留指路，形状与我们的冷面同构。→ **纯机制可移植**，是我们冷面纪律的最佳外部范本。

### R7 ★ opencode：子会话**新上下文**（不继承父对话）
- 出处：`packages/core/src/tool/plugin/subagent.ts:55`：「New child sessions start with fresh context, so include all relevant context and instructions when you don't pass a sessionID.」；深度上限 `:125`。
- 独门点：**显式地让子任务不继承父对话**（多数家是继承）。
- 我们没有：我们的子任务入口是包线，但**「子任务不继承父对话、只继承必要上下文＋验收命令」**还没有明文。
- **基线归位**：ctx-first（部分）——显式「子任务不继承父对话」。→ **纯机制可移植**，与我们的「下一轮不天然继承对话史」同向。

### R8 ★ zcode：恢复后残留工作**显式收口、不静默**
- 出处：`apps/zcode-cli/packages/core/src/runtime/methods/background-notifications.ts:68`–`:69`（「durable 痕迹——崩溃重启后后台子进程已死、通知不可恢复，resume 会把残留 admitted 收口为 discarded(session_resumed)（**留痕不静默**，同一语义）」）。
- 独门点：崩溃恢复不是「重新开跑」，而是**把孤儿显式标成孤儿**。
- 我们没有：我们的「冷读续跑」有类似纪律（dsh `packages/core/agent-loop/src/index.ts:800` 的孤儿 turn 补尾），但 zcode 把它做成了**同一语义常量**（`discarded(session_resumed)`），可被机器判读。
- **基线归位**：ctx-first（部分）——恢复后的孤儿被**显式标成孤儿**而非静默丢弃。→ **纯机制可移植**，与我们的冷面只增不减同向。

### R9 ★ pi-agent：失败那次以**持久化上下文编辑**抹出
- 出处：`packages/coding-agent/src/core/agent-session.ts:1313`、`:1336`（`appendContextEdit(targetId, null)`）、`:1332`（找不到源条目时**抛错**而非静默）。
- 独门点：**「不进模型上下文」被做成账上的一次可重放编辑**，且映射失败即抛错（fail-closed）。
- 我们没有：我们的「失败证据不进下轮」目前是会话层的约定，没有账上的一次显式编辑。
- **基线归位**：ctx-first（部分）——「不进模型上下文」做成账上的一次可重放编辑。→ **纯机制可移植**，比 dsh/opencode 的临时丢弃更贴我们。

### R10 ★ zcode：连续「快速回填」熔断（空转检测）
- 出处：`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop-state.ts:24`–`:25`（阈值 3/3）、`:192`（`shouldBlock`）、`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:168`–`:175`（熔断即抛错收口）。
- 独门点：**「压实了很多次但工具轮没长进」＝空转**，这是「饱和」型停机判据的一种。
- 我们没有：我们的 AGT-22 三判据候选（轮数/预算/饱和）里，**饱和**这一格在六家里只有 zcode 有一个近似物。
- **基线归位**：底子无关纯机制（饱和型停机判据）。→ **纯机制可移植**，可直接喂 AGT-22 的「饱和」候选格。

### R11 ★ raven：钩子回滚**不消耗迭代额度**
- 出处：`raven/agent/loop/turn_path.py:1328`–`:1332`、`:1362`（`iteration -= 1`）。
- 独门点：回滚重采样时**额度不被吃掉**——「打回不算失败」。
- 我们没有：我们的轮数/额度怎么算「打回」这一笔，六家都没答案；raven 给了一个可抄的约定。

---
- **基线归位**：底子无关纯机制（额度记账口径）。→ **纯机制可移植**，可抄作「打回不算失败」的额度约定。

## 清单三 · chat-first 包袱清单（点名为什么不学）

> 每条：**点名谁 ｜ 为什么不学（带出处）｜ 若要学，须先改造什么**

### B1 ★ 「完成＝模型不再调工具」（六家全有）
- 点名：opencode `packages/core/src/session/runner/step.ts:330`；zcode（break 出口 `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:264`）；mcode `packages/agent-core/src/event-bridge/types.ts:90`；dsh `packages/core/agent-loop/src/agent.ts:593`；pi-agent `packages/agent/src/agent-loop.ts:192`；raven `raven/agent/loop/turn_path.py:1419`（靠工具轮落空）。
- **为什么不学**：这是「对话看起来满意」的机器化版本——与我们的「唯一 done 定义＝验收命令判过」正面冲突。**六家全有**＝行业默认，**也正是我们最不能裸学的**。
- **若要学**：只能作为**降级面**（命令判不过但模型不再动手时，允许转人工/记待裁），**不得作为完成判据**。

### B2 ★ 步数上限触顶后「禁工具逼写总结」（opencode 独有）
- 点名：opencode —— `packages/core/src/session/runner/llm.ts:261`（触顶判定）、`:276`–`:280`（追加 `MAX_STEPS_PROMPT`、`toolChoice: "none"`）、`packages/core/src/session/runner/max-steps.ts:1`（提示词全文）。
- **为什么不学**：用**对话手段**收尾（禁工具→让模型写总结），本质是「用嘴收工」；在我们这儿会把「验收命令没跑」变成「模型写了份总结」＝假绿。
- **若要学**：只抄「触顶后关掉工具面」这个动作（防止继续改文件），**不抄**「让模型自己说完成了」；触顶的正确收口是**记待裁/打回**，不是出总结。

### B3 ★ 「恢复后重新开始」的裸 resume（pi-agent / zcode）
- 点名：pi-agent `packages/coding-agent/src/core/session-manager.ts:1032`；zcode `apps/zcode-cli/packages/core/src/runtime/methods/hooks.ts:22`。
- **为什么不学**：两者都是**把同一会话重新打开**（接着聊），我们的恢复应当是**重装配热面＋冷面指针**，不是接着聊。**这是最隐蔽的一种包**——它看起来像「支持恢复」，实际是把对话连续性当成了状态。

### B4 ★ 裁判 fail-open（zcode 独有）
- 点名：zcode —— `apps/zcode-cli/packages/contracts/src/tools/target.ts:293`–`:298`。
- **为什么不学**：**直接违反我们的 fail-closed 纪律**——裁判坏输出＝放行＝「算完成」。他们的理由是产品语义（别把已交付的 goal 卡住），我们的理由相反（没证据就是红）。
- **若要学**：只取「裁判独立于执行环」的形状，**取走之前先把它改成 fail-closed**。

### B5 ★ 压实摘要躺在对话历史里（六家全有）
- 点名：opencode `packages/core/src/session/compaction.ts:85`；zcode `apps/zcode-cli/packages/core/src/agent/compact-session.ts:23`；mcode `packages/agent-modules/context-manager/src/manager.ts:513`；dsh `packages/compaction/compaction/src/index.ts:113`；pi-agent `packages/coding-agent/src/core/compaction/compaction.ts:431`；raven `raven/agent/window/compaction.py`。
- **为什么不学**：摘要进了对话史＝**压缩即遗忘的合法化**；模型之后看到的是「自己过去的摘要」而非**账里的路标**。我们的冷面只增不减，且**摘要与证据分离**（摘要可失真，证据不可）。
- **若要学**：把摘要当**指针**（指回账里的原文条目），不当内容。

### B6 ★ 「提醒型」资源治理（zcode 的 token 预算）
- 点名：zcode —— `apps/zcode-cli/packages/core/src/context/total-tokens.ts:2`（15,000,000）＋`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:438`–`:449`（写一条系统提醒）。
- **为什么不学**：**提醒不是判据**——它只把预算数字塞进上下文，靠模型自己节制；在我们的闸门体系里，**预算必须是硬停机面**，否则预算就是建议。
- **若要学**：把同一份计数搬到**账**上，由闸门读账执行，不由模型读上下文自省。

### B7 ★ 缺省无界的预算与上限（raven / opencode）
- 点名：raven —— 墙钟预算「缺省无界」（`raven/agent/loop/turn_path.py:1246`–`:1248`）；opencode —— `agent.info.steps` 可缺省＝**无上限**（`packages/core/src/session/runner/llm.ts:261` 的 `!== undefined` 判据）。
- **为什么不学**：**缺省无界＝缺省可无限循环**；我们的门禁是 fail-closed（缺件即红），上限必须**缺省存在**。

### B8 ★ 全量继承对话史当上下文（六家全有）
- 点名：opencode `packages/core/src/session/history.ts:196`–`:224`；zcode `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:190`–`:197`；mcode `packages/agent-modules/context-manager/src/manager.ts:220`–`:265`；dsh `packages/core/agent-loop/src/agent.ts:734`；pi-agent `packages/agent/src/agent-loop.ts:223`、`:284`；raven `raven/agent/context/builder.py:167`。
- **为什么不学**：这**就是**基线假设要证伪的那一格，而六家全部证实为 chat-first——「业界都这么做」在此**恰好是要拒绝的那条**。我们每轮重装配＝热面证据＋冷面指针，**下一轮不天然继承对话史**。
- **若要学**：无。这是基线本身。

### B9 ★ 子代理默认小额度（zcode 4 / raven 15）
- 点名：zcode `apps/zcode-cli/packages/core/src/runtime/methods/subagent.ts:340`；raven `raven/agent/subagent/backends/raven_loop.py:222`。
- **为什么不学**：不是「不学额度」，而是**不学「子代理额度＝父循环额度的附属」这种从属关系**。子任务是独立包线，**它有自己的验收命令和自己的账**，额度应当从子任务自身判，不从父轮次派生。

---

## 四、锚点报告给立法批的三句话（不写法条，只给实证面）

1. **我们领先的格子**：「验收命令判过＝唯一 done 定义」——**六家 0/6**；最接近的 zcode/mcode 裁判本体仍是模型，且 zcode fail-open（`apps/zcode-cli/packages/contracts/src/tools/target.ts:293`）。立这条＝领先，不是跟风。
2. **我们不能裸学的格子**：完成判据（①）与上下文装配（⑥）——**六家 6/6 是 chat-first**；照搬即引漂。机制层（打回接缝、压实、检查点、失败留证）**可以搬**，且其中「失败不进下轮上下文只留证」已是 4/6 共识，可作外部背书。
3. **我们欠的三个制度答案**（业界也欠，但形态不同）：①**上限归属与耗尽后语义**（六家有上限，但没人答「父子如何分账、耗尽写不写进账」）；②**打回的额度语义**（raven 给了「回滚不消耗额度」的可抄约定，`raven/agent/loop/turn_path.py:1362`）；③**状态与对话的分离形态**（pi-agent/mcode/raven 三家给的三种形态，都还把账做成会话的一部分）。
