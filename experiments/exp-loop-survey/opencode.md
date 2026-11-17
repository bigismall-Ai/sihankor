# opencode · 六问对表卡

- 仓：https://github.com/sst/opencode ｜ license：MIT（仓 LICENSE 首行「MIT License / Copyright (c) 2025 opencode」）｜ clone hash：`a0777f31820221419492a0324fa0fc4cb8e6e66a` ｜ clone 日期：2026-11-17
- 取件级别：**源码抽样**（`packages/core/src/session/runner/` 全 8 文件精读；`session/` 下 compaction/history/model-request/context 抽样；`packages/schema/src/config/compaction.ts`、`packages/schema/src/agent.ts` 全文；README 未读，全部结论出自源码）。
  - ①源码抽样（精读）｜②源码抽样｜③源码抽样（精读）｜④源码抽样｜⑤源码抽样｜⑥源码抽样（精读）

---

## ① 主循环骨架

**三层嵌套，但「执行环 × 评估环」不分立——评估环根本不存在。**

驱动入口是 `SessionRunner.drain`（`packages/core/src/session/runner/llm.ts:63`），三层骨架：

1. **drain 层（turn 驱动）**：`while (true)` — `packages/core/src/session/runner/llm.ts:216`
   ```typescript
   while (true) {
     const next = yield* advanceToStep()
     if (next._tag !== "Ready") return next
     continuing = yield* runStep(next.context, step, input.interruption)
   ```
2. **advanceToStep 层（边界准备）**：`while (true)` — `packages/core/src/session/runner/llm.ts:84`，职责是「取 inbox 待办 → 准备上下文 → 交出 Ready」，空闲时返回 `Complete`。
3. **runStep 层（attempt 重试）**：`while (true)` — `packages/core/src/session/runner/llm.ts:249`，内层只管同一 step 的流式请求失败重试与压实恢复。

真正跑模型的一步在 `packages/core/src/session/runner/step.ts`（`steps.attempt(...)` 调用点 `packages/core/src/session/runner/llm.ts:295`）。

**「评估环」不在本仓**：完成与否由模型是否再调工具决定（`packages/core/src/session/runner/llm.ts:262` 的 transcript 构造与 `packages/core/src/session/runner/step.ts:328` 的 `needsContinuation`），没有独立裁判面。

- 基线归位：**底子无关纯机制**（三层嵌套本身是纯骨架）
- 基线兼容性：**纯机制可移植** —— 但「轮」的推进方式（从 inbox 取下一条待办、`step++`）把**状态载体绑定在会话队列上**：下一轮上下文是「上一轮对话 + inbox 里新来的东西」，这是 chat-first 味的结构。

---

## ② 打回/重试

**三条打回/重试面，全部由外部判定，循环只执行。**

**面 A：模型请求失败重试**（唯一真正「回到下一轮」的机制）

- 证据：`packages/core/src/session/runner/retry.ts:32`（策略入口 `policy`）、`:48`（插件钩子可否决重试）
  ```typescript
  const next = yield* decide(input)
  if (!next) return { retry: false as const }
  ```
- 退避表：`packages/core/src/model-retry.ts:25`（`Schedule.recurs(10)`，2s 指数、上限 10s/次）、`:44`（网络不可达另走 1 小时窗口）、`:65`（`MAX_TIMEOUT_RETRIES = 3`）、`:86`（`retry: input.retry && timeouts <= MAX_TIMEOUT_RETRIES`）。
- 谁判：`ModelRetry.policy` 机械判（可重试性由 `isRetryable` 给），插件钩子 `session.retry` 可改判（`packages/core/src/session/runner/retry.ts:39`–`:47`）。
- 带进下一轮的东西：**失败的那条 assistant 消息作废**——`packages/core/src/session/runner/llm.ts:344`（`if (outcome.freshAssistant) assistantMessageID = SessionMessage.ID.create()`），重试用全新 assistant 消息 ID，同一份已装配上下文重发。

**面 B：工具调用被拒 → 打断整个 step**（不是重试，是中止）

- 证据：`packages/core/src/session/runner/step.ts:321`
  ```typescript
  if (tools.declines.length > 0) {
    if (input.isLocationClosed()) return Outcome.Completed({ needsContinuation: true })
    return yield* Effect.interrupt
  }
  ```
- 触发方是人工权限裁决（见 ③ 面 C）。

**面 C：输出 token 触顶 → 合成续跑指令重发**（`OutputLimit` 面）

- 证据：`packages/core/src/session/runner/llm.ts:346`（`OutputLimit` 处理）、`:364`–`:372`（连续 3 条 assistant 都是 `finish === "length"` → 抛 `StepFailedError`，类型 `output-limit`）。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— 「失败那次不作废、换新消息重发」是纯机制；且 opencode 有一点比大多数家干净：**模型请求失败不把半截输出喂回模型**（`packages/core/src/session/runner/llm.ts:344` 换新 ID 重建），失败证据留在 session 事件流里，不进对话面自愈——与 ctx-first 同向。

---

## ③ 停机判据（主菜）

**没有一个判据是「验收命令跑绿」。停机理由分五层：**

### 层 A — step 级退出理由（`Outcome` 五变体）

定义：`packages/core/src/session/runner/step.ts:30`–`:41`；产出点 `packages/core/src/session/runner/step.ts:328`–`:330`

| # | 理由 | 触发 | 位置 |
|---|---|---|---|
| 1 | `Completed{needsContinuation}` | 模型不再要工具 | `packages/core/src/session/runner/step.ts:330` |
| 2 | `OutputLimit` | 输出 token 截断 | `packages/core/src/session/runner/step.ts:329` |
| 3 | `Retry` | 请求失败且判定可重试 | `packages/core/src/session/runner/step.ts:317` |
| 4 | `Compacted` | 压实后重发 | `packages/core/src/session/runner/step.ts:208` |
| 5 | `RecoverFull` | 溢出恢复 | `packages/core/src/session/runner/step.ts:243` |

### 层 B — 轮数/步数上限（**prompt 级硬停，不是计数器停机**）

- 证据：`packages/core/src/session/runner/llm.ts:261`
  ```typescript
  const stepLimitReached = loaded.agent.info.steps !== undefined && step >= loaded.agent.info.steps
  ```
- 触顶后的动作**不是**结束循环，而是**换一种玩法再跑一次**：`packages/core/src/session/runner/llm.ts:276`–`:280` 把 `MAX_STEPS_PROMPT` 追加进消息体、并把 `toolChoice` 钉成 `"none"`（工具全禁），逼模型交一份纯文本总结。
- 提示词全文：`packages/core/src/session/runner/max-steps.ts:1`–`:16`（首行 `CRITICAL - MAXIMUM STEPS REACHED`，末句 `Respond with text ONLY.`）。
- 上限来源：`packages/schema/src/agent.ts:33`（`steps: PositiveInt.pipe(optional)`，agent 配置项，可缺省＝**无上限**）。

### 层 C — 人工闸（权限裁决）

- 证据：`packages/core/src/permission.ts:206`（`effects.includes("ask") ? "ask" : "allow"`）、`:265`（`Permission.ask` 挂起等裁决）。
- **无人值守时 fail-closed**：`packages/core/src/permission.ts:222`
  ```typescript
  return {
    effect: "deny",
    message: `Permission ${input.action} needs approval, and nobody is present to give it`,
  ```
- 工具被拒 → 打断 step（`packages/core/src/session/runner/step.ts:321`）。

### 层 D — 预算/容量类

- 24. **上下文压力**：自动压实，阈值＝上下文窗口按 `buffer` 留余量（默认「80% 满即压」）— 配置面 `packages/schema/src/config/compaction.ts:16`–`:27`（`auto` / `background` / `keep` / `buffer`）。
- 25. **压实失败** → `StepFailedError` — `packages/core/src/session/runner/llm.ts:255`。
- 26. **溢出（provider 拒收超长上下文）** → 压实后重试一次 — `packages/core/src/session/runner/llm.ts:319`–`:325`（`recoverOverflow`），失败即 `RecoverFull`/抛错。
- 27. **输出 token 连续 3 次截断** → 失败 — `packages/core/src/session/runner/llm.ts:364`–`:372`。

### 层 E — 会话生命周期

- 28. **inbox 无待办** → `Complete` 收口 — `packages/core/src/session/runner/llm.ts:71`–`:76`、`:179`、`:188`。
- 29. **Location 关闭**（进程/会话销毁）→ `Reloaded` — `packages/core/src/session/runner/llm.ts:85`–`:91`。
- 30. **人工取消** → `interruption: "user"` — `packages/core/src/session/runner/llm.ts:42`、`:72`。
- 31. **崩溃遗留**：孤儿压实/工具调用事后补写为失败 — `packages/core/src/session/runner/llm.ts:389`、`:419`。

### 未找到（检索面写明）

- **全局 token / 金额 / 时间预算停机**：未找到。检索 `packages/core/src/` 全域 grep `budget|maxTokens|tokenBudget|costLimit`（命中只有 compaction 的 `keep`/`buffer` 与 metrics 的 cost 统计，核心循环层无预算判据）。
- **「验收命令跑绿」式节点闸停机**：未找到。检索 `packages/core/src/session/runner/` grep `maxSteps|max_steps|maxTurns|maxIterations|verify|acceptance|acceptanceCommand|test`（命中只有 `agent.info.steps` 这一处上限与 `steps` 变量名）。

- 基线归位：**chat-first**
- 基线兼容性：**包袱（依赖对话连续性，学了反引漂解）** —— 「完成」的唯一来源是「模型不再调工具」（`packages/core/src/session/runner/step.ts:330`）；步数上限触顶后 opencode 并不停机，而是**禁工具逼模型写总结**（`packages/core/src/session/runner/max-steps.ts:1`），即用对话手段收尾而非用机构判据收尾。照搬进 ctx-first，等于把「唯一 done 定义＝验收命令跑绿」替换成「模型说 done」。

---

## ④ 失败信息进下轮

**分三种处理，没有「全量塞进下一轮」：**

1. **工具失败 → 以错误工具结果进下轮（可见）**：证据 `packages/core/src/session/runner/to-llm-message.ts:130`
   ```typescript
   if (tool.state.status === "error") {
     return ToolResultPart.make({
       id: tool.id, name: tool.name,
       result: { error: tool.state.error, content: tool.state.content ?? [] },
   ```
2. **流被截断/崩 → 已跑的本地工具结果保留、未跑的调用丢弃、输入类错误保留让模型重发**：证据 `packages/core/src/session/runner/to-llm-message.ts:149`（注释「A failed stream is retried from what had already happened」）、`:162`–`:170`（`cut` 分支：只保留 `ranTool` 或 `tool.input` 类错误）。
3. **模型请求失败 → 半截输出不进派生历史**：重试时另起一条新的 assistant 消息（`packages/core/src/session/runner/llm.ts:344`：`if (outcome.freshAssistant) assistantMessageID = SessionMessage.ID.create()`），失败那次的半截内容不进下一轮请求体；失败本身以 step 失败事件落库留证（`packages/core/src/session/runner/step.ts:303`：`if (record.failure) yield* publisher.publishStepFailure({ ...usage, snapshot, files })`）。

另有一个「冷面」：压实把一段历史换成摘要节点——`packages/core/src/session/compaction.ts:85`（「A summary fills `text`, and references the messages it keeps verbatim with `metadata.keepID`; history …」），压实后的历史边界由 `packages/core/src/session/history.ts:196`–`:224` 的 `messageEntries` 认。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— 携带策略与基线正交；opencode 最值得抄的一条是 ② 面 A 里的「失败那次换新消息重发、不把半截输出喂回模型」，与 ctx-first 的「失败证据留档、对话面不自愈」同向。

---

## ⑤ 长程支撑

**四项全在，且都落在同一个耐久 session 存储上（DB 里的消息表）。**

1. **Checkpoint（语义耐久点）** — 每步前后落库，崩溃后由投影重放补尾：`packages/core/src/session/runner/llm.ts:389`（`settleStaleCompactions`，把遗留的 `running` 压实补写成 failed）、`:419`（`settleStaleToolCalls`，把遗留的 streaming/running 工具补写成 failed，并带上子代理 sessionID：`packages/core/src/session/runner/llm.ts:427`–`:428`）。
2. **Resume** — 会话重开即唤醒：`packages/core/src/session/session.ts:326`（`if (input.resume !== false && ...) yield* execution.wake(sessionID)`）。
3. **Subtask decomposition** — `subagent` 工具开子会话：`packages/core/src/tool/plugin/subagent.ts:52`（描述「Spawns an agent in a child session」）、`:125`（深度上限，可配 `experimental.subagent_depth`）。**子会话是新上下文**：`packages/core/src/tool/plugin/subagent.ts:55`——「New child sessions start with fresh context, so include all relevant context and instructions when you don't pass a sessionID.」
4. **Context compaction** — 自动压实（`packages/core/src/session/compaction.ts`），阈值/留存由 `packages/schema/src/config/compaction.ts:16`–`:27` 定。
5. **另有**：工作区快照与回滚（`packages/core/src/session/session.ts:335`–`:361`，`revert.stage/clear/commit`）——回滚的是**工作区状态**，不是上下文。

- 基线归位：**ctx-first（部分）**
- 基线兼容性：**纯机制可移植，但有一处值得当范本** —— 「子会话新上下文、不继承父对话」（`packages/core/src/tool/plugin/subagent.ts:55`）与我们的「下一轮不天然继承对话史」同构；差别是 opencode 的子会话仍以「父会话的一段 prompt」为唯一入口，而我们的子任务入口是**验收命令**。

---

## ⑥ 上下文装配

**消息体＝全量继承（chat-first）；被重装配的只有 system prompt 与 instructions。**

- 证据：`packages/core/src/session/model-request.ts:106`–`:137`（`baseTranscript`）——`system` 段每次现拼（`:116`–`:126`），`messages` 段直接摊平已装配的历史：
  ```typescript
  messages: input.messages.flatMap((message) =>
    toLLMMessages([message], input.model.ref, providerMetadataKey).map(
  ```
- 历史来源：`packages/core/src/session/history.ts:282`（`SessionHistory.load` → `messageEntries`），`packages/core/src/session/history.ts:196`–`:224`（`messageEntries` 以「最近一次压实」为边界取其后全部消息）——**滚动继承，没有「按需挑拣」这一层**。
- 每步重装配的是上下文**外壳**：`packages/core/src/session/runner/llm.ts:262`（`baseTranscript({...loaded.initial, loaded.messages})`）、`:269`–`:283`（`context.request.primary` 每次重新发 system + messages）。
- 冷面只有一处成建制：**压实摘要**（`packages/core/src/session/compaction.ts:85`，历史区间被摘要节点替换）。

- 基线归位：**chat-first**
- 基线兼容性：**包袱（依赖对话连续性，学了反引漂解）** —— 每轮全量继承派生历史（`packages/core/src/session/history.ts:196`–`:224` ＋ `packages/core/src/session/model-request.ts:128`），ctx-first 的「每轮重装配＝热面证据＋冷面指针」纪律**只落在 system/instructions 层**，从未落到消息体层。照搬会让轮与轮之间的唯一状态载体退化成对话历史本身。

---

## 基线兼容性总表

| 问 | 归位 | 兼容性 | 理由 |
|---|---|---|---|
| ① 主循环骨架 | 底子无关纯机制 | 纯机制可移植 | 三层 drain→advanceToStep→runStep（`packages/core/src/session/runner/llm.ts:216`/`:84`/`:249`）是纯结构；但轮次推进绑在 inbox 队列上，带 chat-first 味。 |
| ② 打回/重试 | 底子无关纯机制 | 纯机制可移植 | 判定权在 `ModelRetry.policy`＋插件钩子（`packages/core/src/session/runner/retry.ts:48`），循环只执行；失败那次换新消息重发（`packages/core/src/session/runner/llm.ts:344`）。 |
| ③ 停机判据 | chat-first | 包袱（依赖对话连续性，学了反引漂解） | 完成＝模型不再调工具（`packages/core/src/session/runner/step.ts:330`）；步数上限触顶不禁停而禁工具逼总结（`packages/core/src/session/runner/max-steps.ts:1`）；无验收命令闸、无全局 token 预算（检索面见 ③ 末）。 |
| ④ 失败信息进下轮 | 底子无关纯机制 | 纯机制可移植 | 工具失败以 error 结果进下轮（`packages/core/src/session/runner/to-llm-message.ts:130`）；流失败只留已跑结果（`:149`–`:170`）；模型请求失败不喂回模型。 |
| ⑤ 长程支撑 | ctx-first（部分） | 纯机制可移植 | checkpoint/resume/子代/压实四件齐（`packages/core/src/session/runner/llm.ts:389`、`:419`；`packages/core/src/session/session.ts:326`；`packages/core/src/tool/plugin/subagent.ts:55`；`packages/core/src/session/compaction.ts:85`）；子会话新上下文这条值得当范本。 |
| ⑥ 上下文装配 | chat-first | 包袱（依赖对话连续性，学了反引漂解） | 消息体每轮全量继承（`packages/core/src/session/history.ts:196`–`:224` ＋ `packages/core/src/session/model-request.ts:128`），重装配只覆盖 system/instructions 层（`packages/core/src/session/runner/llm.ts:262`）。 |

---

## 本仓检索足迹（证明找过哪里）

**目录/包级**
- `ls packages/`、`ls packages/core/src/session/runner/`、`ls packages/core/src/session/`、`ls packages/core/src/tool/plugin/`、`ls packages/schema/src/config/`

**逐文件精读（源码）**
- `packages/core/src/session/runner/llm.ts`（全文 470 行）
- `packages/core/src/session/runner/step.ts`（grep 窗口 280–399 行）
- `packages/core/src/session/runner/retry.ts`（全文 78 行）、`packages/core/src/session/runner/max-steps.ts`（全文 16 行）
- `packages/core/src/model-retry.ts`（全文 134 行）
- `packages/core/src/session/model-request.ts`（grep 窗口 100–150 行）
- `packages/core/src/session/runner/to-llm-message.ts`（grep 窗口 125–175 行）
- `packages/core/src/session/history.ts`（grep 窗口 25–300 行）
- `packages/core/src/permission.ts`（grep 窗口 195–265 行）
- `packages/core/src/tool/plugin/subagent.ts`（grep 窗口 1–145 行）
- `packages/schema/src/config/compaction.ts`（全文 28 行）、`packages/schema/src/agent.ts`（grep `steps`）

**grep 模式**
- `while \(|for \(;;\)|do \{`（`packages/core/src/session/`）
- `maxSteps|max_steps|maxTurns|maxIterations|verify|acceptance`（`packages/core/src/session/runner/`）
- `budget|maxTokens|tokenBudget|costLimit`（`packages/core/src/`）
- `needsContinuation|Outcome|Retry|OutputLimit|Compacted|RecoverFull`（`packages/core/src/session/runner/step.ts`）
- `compaction|threshold|prune`（`packages/core/src/`、`packages/schema/src/config/`）
- `Permission\.ask|"ask"|askUser|Question`（`packages/core/src/`）
- `revert|Snapshot\.`（`packages/core/src/`）

**git**
- `git -C <vendor> rev-parse HEAD` → `a0777f31820221419492a0324fa0fc4cb8e6e66a`（与名册一致）

**未做（只读约束）**：未安装依赖、未构建、未运行任何脚本或测试、未修改 vendor 仓任何文件；本仓只新增本文件。
