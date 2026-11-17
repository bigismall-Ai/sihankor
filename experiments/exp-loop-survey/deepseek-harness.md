# deepseek-harness · 六问对表卡

- 仓：https://github.com/deepseek-ai/deepseek-harness ｜ license：MIT ｜ clone hash：`39163dd3…` ｜ clone 日期：2026-11-17
- 取件级别：**源码抽样**（主循环 `packages/core/agent-loop/src/agent.ts` 751 行逐段读完；其余 12 个包按需精读 src 片段；README 仅作交叉佐证，凡 README 级证据均已标注「README 级」）。
  - ①源码抽样（精读）｜②源码抽样｜③源码抽样（精读）｜④源码抽样｜⑤源码抽样｜⑥源码抽样（精读）

---

## ① 主循环骨架

**三层嵌套循环，不是一个平铺循环；但「执行循环」与「评估循环」并未分离——评估被显式推迟。**

骨架是 `ReactLoopAgent`（`packages/core/agent-loop/src/agent.ts:112`），驱动入口在 `kick()`：

- 证据：`packages/core/agent-loop/src/agent.ts:274`
  ```typescript
  private async kick(): Promise<void> {
    try {
      while (await this.turn()) {}
  ```
- 证据：`packages/core/agent-loop/src/agent.ts:333`（turn 层，`turn()` 开头）
- 证据：`packages/core/agent-loop/src/agent.ts:350`（turn 内的 step 循环 `while (true) {`）
- 证据：`packages/core/agent-loop/src/agent.ts:441`（`step()` 定义）与 `packages/core/agent-loop/src/agent.ts:450`（step 内的 attempt 循环 `while (true) {`）

三层即：**driver/turn（kick）→ turn/step（turn）→ step/attempt（step）**。`step()` 内层循环只管同一 step 的请求重试（`packages/core/agent-loop/src/agent.ts:569` 的 `continue`）。

**「评估循环」不在本仓**：目标轮的完成判据由模型自己给。README 级证据明确写着「No independent evaluator — the model-facing goal policy decides when evidence is sufficient for completion and whether a blocker is semantically unchanged; evaluator-backed certification remains deferred」（`packages/goal/goal-round-driver/README.md:125`，README 级）。代码侧对应 `packages/goal/tool-goal/src/index.ts:294`：`ctx.goals.complete(execution.agent, ref)` 由模型调用的 `update_goal complete` 触发。

**第二层「轮」不是独立评估器，而是同一个会话里的续跑驱动**：`packages/goal/goal-round-driver/src/index.ts:190` 起，驱动在 idle 时把一条 `<goal_round>` 提示排进**同一个 inbox / 同一个会话**，不新开 agent、不 fork。

- 证据：`packages/goal/goal-round-driver/src/index.ts:190`
  ```typescript
  const round = goal.roundsStarted + 1
  const content = renderGoalRoundPrompt(goal, round)
  const message = createUserMessage({
    content,
  ```

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— 三层嵌套（driver→turn→step→attempt）是纯骨架，不预设状态住在哪；但「轮」只能靠往同一会话里再灌一条提示来续跑，这一点是 chat-first 味的。

---

## ② 打回/重试

有**三条彼此独立的打回/重试面**，没有一条是循环自己判定的——判定权都在插件监听器手里。

**面 A：step 准入打回（`agent/pre-step` waterfall 返回 `reject`）**

- 证据：`packages/core/agent/src/runtime-types.ts:139`
  ```typescript
  export type PreStepDecision =
    | { kind: 'reject' }
    | {
        kind: 'enter'
  ```
- 证据：`packages/core/agent-loop/src/agent.ts:354`（拒绝即整轮 `blocked`，且**不花模型调用**）
  ```typescript
  if (decision.kind === 'reject') {
    turnEnds = { kind: 'blocked' }
    return false
  }
  ```
- 谁决定：插件监听器。`goal-round-driver` 用它做竞态栅栏，失效时返回 `reject` 并把其他已认领消息还回 inbox（`packages/goal/goal-round-driver/src/index.ts:408`、`:449`），同时记 blocker `prompt-rejected`（`packages/goal/goal-round-driver/src/index.ts:431`）。

**面 B：模型请求失败重试（`agent/request-error` waterfall 返回 `retry`）**

- 证据：`packages/core/agent/src/runtime-types.ts:149`：`export type RequestErrorAction = { kind: 'retry' } | undefined`
- 证据：`packages/core/agent-loop/src/agent.ts:566`（`retry` → 原地 `continue`，同 step 重来）
  ```typescript
  if (action?.kind !== 'retry') {
    throw LlmError.fromFailure(finish.failure)
  }
  continue
  ```
- 谁决定：监听器。内置实现是 `llm-retry` 插件（`packages/llm/llm-retry/src/index.ts:241`），上限 `policy.maxRetries`（`packages/llm/llm-retry/src/index.ts:221`），并写耐久事件 `llm/retry` / `llm/retry-started`（`packages/llm/llm-retry/src/types.ts:9`、`:11`）。
- **带进下一轮的东西**：同一个 step 复用同一份已渲染装配，不重新装配、不重跑 `agent/pre-step`、不重复准入用户消息（README 级：`packages/core/agent-loop/README.md:120`）。失败尝试的半截输出落成 `assistant/attempt`（`packages/core/agent-loop/src/agent.ts:533`）。

**面 C：重复调用告警（不否决，只提醒）**

- 证据：`packages/guard/repeat-tool-reminder/src/index.ts:220`
  ```typescript
  ctx.on('tools/post-execute', async (exec, _result, next): Promise<PostToolDecision> => {
    const reminder = observe(exec)
    const downstream = await next()
    if (!reminder) return downstream
    return { ...downstream, additionalContexts: prependContext(reminder, downstream.additionalContexts) }
  ```
- 该插件明确「advisory」「without vetoing or rewriting calls」（`packages/guard/repeat-tool-reminder/src/index.ts:2`）。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— 关键设计是「循环只执行，判定权在外部监听器（waterfall 接缝）」，这个接缝本身与基线无关；但 dsh 的三个拒绝面都不产出「节点闸未过」的客观事实，只产出对话内的软提醒。

---

## ③ 停机判据（主菜）

**没有任何一处停机判据是「验收命令跑绿」。** 全部停机理由分五层，逐层列全：

### 层 A — step 级退出理由（`StepEndReason`）

类型：`packages/core/agent-loop/src/agent.ts:63`：`type StepEndReason = Extract<TurnEndReason, { kind: 'completed' | 'max-tokens' }>`

1. **`completed`（模型不再要工具）** — `packages/core/agent-loop/src/agent.ts:593`
   ```typescript
   const toolCalls = message.content.filter(block => block.type === 'tool-call')
   if (toolCalls.length === 0) return { kind: 'completed' }
   ```
2. **`completed`（工具批次自认收尾）** — `packages/core/agent-loop/src/agent.ts:603`：`return result.concluded ? { kind: 'completed' } : null`
3. **`max-tokens`（输出 token 触顶）** — `packages/core/agent-loop/src/agent.ts:590`：`if (finish.kind === 'max-tokens') return { kind: 'max-tokens' }`
4. **`null`（step 正常结束、轮继续）** — `packages/core/agent-loop/src/agent.ts:603`

### 层 B — turn 级理由全集（`TurnEndReasonMap`，合并可扩展）

定义：`packages/core/session/src/types.ts:206`（全 7 变体在同一文件 206–235 行）

| # | 理由 | 触发 | 位置 |
|---|---|---|---|
| 5 | `completed` | 模型收工 | `packages/core/session/src/types.ts:207` |
| 6 | `aborted` + 原因（`user`/`parent`/`hook`/`disposed`/`legacy`） | 人/父/钩子/销毁取消 | `packages/core/session/src/types.ts:209`；产生于 `packages/core/agent-loop/src/agent.ts:412` |
| 7 | `blocked` | step 准入被打回 | `packages/core/session/src/types.ts:211`；产生于 `packages/core/agent-loop/src/agent.ts:355` |
| 8 | `error`（结构化 `LlmFailure`） | 任何未捕获失败 | `packages/core/session/src/types.ts:218`；产生于 `packages/core/agent-loop/src/agent.ts:418` |
| 9 | `max-tokens` | 任一 step 触顶（**跨 step 粘性**，后完成的 step 不得降级） | `packages/core/session/src/types.ts:220`；粘性逻辑 `packages/core/agent-loop/src/agent.ts:379` |
| 10 | `interrupted` | 崩溃遗留的孤儿 turn 事后补写；**活循环从不发出** | `packages/core/session/src/types.ts:227` |
| 11 | `forked` | 只由 fork 种子携带；活循环从不发出 | `packages/core/session/src/types.ts:234` |

### 层 C — driver / 轮次边界

12. **轮内 step 循环退出**：`turnEnds` 已定且 `inbox.nextStep` 空 → `break` — `packages/core/agent-loop/src/agent.ts:405`（同处 402 行先发 `agent/turn-stopping` 串行事件）
13. **首 step 空消息**（醒来消息被删或 enter 被改写为空）→ 记 `completed` 并结束轮 — `packages/core/agent-loop/src/agent.ts:362`
14. **已有收尾理由且本 step 无消息** → `break` — `packages/core/agent-loop/src/agent.ts:359`
15. **driver 循环退出**：`!this.inbox.hasPending` → `turn()` 返回 false → `kick()` 的 `while` 终止 — `packages/core/agent-loop/src/agent.ts:433` 与 `:276`；`hasPending` 定义 `packages/core/agent-loop/src/inbox.ts:91`

### 层 D — goal 轮驱动（本仓唯一的「轮数预算」，也是最接近「计数停机」的一层）

16. **轮数上限耗尽** → 记 blocker `round-limit` — `packages/goal/goal-round-driver/src/index.ts:182`
    ```typescript
    if (goal.roundsStarted >= goal.maxGoalRounds) {
      ctx.goals.block(agent, goalRef(goal), {
        code: 'round-limit',
        message: `Goal reached its configured limit of ${goal.maxGoalRounds} rounds.`,
      })
    ```
17. **目标阶段已非 active**（blocked/paused/complete）→ 停止续跑 — README 级 `packages/goal/goal-round-driver/README.md:53`
18. **模型报 blocked 需连续 N 轮** — `packages/goal/tool-goal/src/index.ts:287`：`if (args.action === 'blocked' && authority.kind === 'goal-round' && authority.goal.roundsStarted < resolved.blockedAfterConsecutiveRounds) {`
19. **子代未静默** → 本轮推迟 — `packages/goal/goal-round-driver/src/index.ts:179`（`await Promise.race([subagents.waitForTreeWork(agent), unloading.promise])`）
20. **上一轮以 max-tokens 收尾** → 驱动停 — README 级 `packages/goal/goal-round-driver/README.md:53`
21. **耐久写失败** → 解除武装，不再起下一轮 — README 级 `packages/goal/goal-round-driver/README.md:53`、`:73`
22. **插件卸载 / agent 被取消** → 停 — README 级 `packages/goal/goal-round-driver/README.md:53`
23. **目标被改（revision fence）** → 在飞轮次作废、驱动跟新 revision 续 — `packages/goal/goal-round-driver/src/index.ts:402`（`attempt.stale = true`）、README 级 `:53`

### 层 E — 其他插件级上限/闸

24. **请求重试上限** `maxRetries` — `packages/llm/llm-retry/src/index.ts:221`
25. **连续唤醒预算** `maxConsecutiveWakes`（以「轮」计的预算，用户消息才补） — `packages/jobs/tool-jobs/src/index.ts:255`、README 级 `packages/jobs/tool-jobs/README.md:44`
26. **工具调用超时** → `TOOL_TIMEOUT`（fail-closed，不竞速不弃单） — `packages/guard/timeout-policy/src/index.ts:57`、`:73`
27. **上下文压力阈值**（`thresholdRatio` × contextWindow，超阈即压实） — `packages/compaction/compaction-basic/src/config.ts:78`、`:191`
28. **人工审批闸**（`ask` 策略下工具调用挂起等人类/机器应答器裁决；缺应答器 → `unavailable` fail-closed） — README 级 `packages/interaction/user-approval/README.md:12`、`:78`
29. **人工取消** `agent.cancel()` — `packages/core/agent-loop/src/agent.ts:192`

### 未找到（明确列出检索面）

- **全局 token / 金额 / 时间预算停机**：未找到。检索 `packages/` 全域 grep `budget`（命中均为 `delegationDepth` 注释、`tool-jobs` 唤醒预算、字节预算，无核心循环级 token/currency 预算）。README 级反证：`packages/goal/goal-round-driver/README.md:128`「Round cap, not resource budget — token, currency, time, and provider quota policies remain independent.」
- **「验收命令跑绿」式节点闸停机**：未找到。检索 `packages/` grep `max_turns|maxTurns|max_iterations|maxIterations|max_steps|maxSteps`（仅命中 `packages/subagent/subagent-claude-code/src/run.ts:115` 的 `error_max_turns`——那是外部 Claude Code SDK 适配器的错误码，不是本仓循环判据）。本仓核心循环无任何「跑命令验绿」停机面。

- 基线归位：**chat-first**
- 基线兼容性：**包袱（依赖对话连续性，学了反引漂解）** —— dsh 全部停机理由里，「完成」只有两个来源：模型不再调工具（`packages/core/agent-loop/src/agent.ts:593`）或模型自己调 `update_goal complete`（`packages/goal/tool-goal/src/index.ts:294`）；仓内**没有**独立评估器（`packages/goal/goal-round-driver/README.md:125`），因此「完成」=「模型说完成了」。整套停机集照搬进 ctx-first 基线，等于把「唯一 done 定义＝验收命令跑绿」换成「模型说 done」，正是漂解来源。

---

## ④ 失败信息进下轮

**分四种处理，没有一种是「全量塞进下一轮」。**

1. **模型请求失败 → 丢弃出模型上下文（仅入日志）**。失败尝试落成 `assistant/attempt`，该事件**不挂 `surfaceOp: 'append'`**（对比成功路径 `packages/core/agent-loop/src/agent.ts:588` 明确带 `{ surfaceOp: 'append' }`），故不进入派生历史；重试沿用同一份派生历史重发。
   - 证据：`packages/core/agent-loop/src/agent.ts:533`
     ```typescript
     live.settle(
       'assistant/attempt',
       () => this.session.append('assistant/attempt', { turn, step, stream: live.stream }).seq,
     )
     ```
2. **工具失败 → 以工具结果进下轮（可见）**，并对未配对的调用补合成结果：`TOOL_OUTCOME_UNKNOWN` / `TOOL_NOT_STARTED`（README 级 `packages/core/agent-loop/README.md:132`；合成落盘 `packages/core/agent-loop/src/agent.ts:382`）。
3. **重复调用告警 → 压缩成一条提醒消息**（带专用 source kind，避免被当成人类提示渲染）：
   - 证据：`packages/guard/repeat-tool-reminder/src/index.ts:64`：`const REMINDER_SOURCE: MessageSource = { kind: 'repeat-tool-reminder' }`
   - 提醒文本与阈值（默认 `[3,5,8]`，`packages/guard/repeat-tool-reminder/src/index.ts:53`），参数预览截断到 500 字符（`:56`）。
4. **审批拒绝 → 模型只看到工具结局**（allowed/rejected/cancelled/unavailable），审计事件不进模型上下文 — README 级 `packages/interaction/user-approval/README.md:57`、`:147`。

另有两个「冷面指针」把大载荷挤出上下文：超限工具结果 spill 成「预览 + 定位符」（README 级 `packages/spill/spill/README.md:12`）；历史区间被压实成一个摘要节点（`packages/compaction/compaction/src/index.ts:113`：`A successful run replaces the selected surface span with one summary node`）。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— 「带什么进下一轮」与基线正交，但 dsh 这条最值得抄：**模型请求失败不喂回模型、只留证**（证据面留痕、对话面不自愈），这恰好与 ctx-first 的「失败证据留档」同向；只是 dsh 的留档在 session log 里，不是独立账本。

---

## ⑤ 长程支撑

四项**全部存在**，且都落在同一个耐久 session log 上。

1. **Checkpoint（语义耐久点）** — `packages/session/session-checkpoint-policy/src/index.ts:79`
   ```typescript
   ctx.on('agent/pre-step', async ({ agent }, next): Promise<PreStepDecision> => {
     await ctx.sessions.flush(agent.session)
     return next()
   })
   ```
   另有模型派发前 flush（`:64`）与顶层工具执行前 flush（`:70`）；失败即 fail-closed，适配器/工具体不被调用（`packages/session/session-checkpoint-policy/src/index.ts:58`）。
2. **Resume（冷读 + 崩溃补尾）** — `packages/core/agent-loop/src/index.ts:800`
   ```typescript
   const coldRead = await handle.read(0, undefined, { signal: fused })
   fused.throwIfAborted()
   const persisted = coldRead.events
   const closers = interruptedTurnClosers(persisted)
   if (closers.length > 0) await handle.append(closers)
   ```
   公开入口 `ctx.agents.resume()`（`packages/core/agent-loop/src/index.ts:755`）、配置项 `resumeSessionId`（`:266`）。
3. **Subtask decomposition（子任务分解）** — `packages/subagent/subagent`：spawn/fork 子代理留耐久会话可续聊，ACP/DSH-SDK/Codex/Claude Code 后端一次性执行（README 级 `packages/subagent/subagent/README.md:12`）；深度上限 `maxDepth` 默认 1（`:49`）、并发子代上限 `maxActiveSubagents` 默认 8（`:53`）。另有 `packages/team/agent-team`。
4. **Context compaction（上下文压实）** — `packages/compaction/compaction`（引擎抽象，`packages/compaction/compaction/src/index.ts:119`）+ `packages/compaction/compaction-basic`（阈值/留存比例：默认留存尾段比例 `0.16`（`packages/compaction/compaction-basic/src/config.ts:23`）、压实重试 `compactionRetries` 默认 1（`:105`）、溢出重试 `maxOverflowRetries`）。
5. **另有**：`packages/todo/tool-todo`（清单）、`packages/goal/goal-round-driver`（无人值守多轮）。

**状态住在哪**：目标状态是**事件溯源的独立投影**，不是对话记忆——「Every accepted change is recorded durably in the session log — the only store of goal state — so goal state never depends on transient message delivery」（README 级 `packages/goal/goal/README.md:72`），严格重放折返见 `packages/goal/goal/README.md:100`，且「Goal mutations do not inject model context」（README 级 `packages/goal/goal/README.md:140`）。

- 基线归位：**ctx-first**
- 基线兼容性：**纯机制可移植** —— 长程骨架（flush 点位、冷读续跑、子代树、压实）都与基线无关；真正值得抄的是**状态住在严格重放的事件投影里、模型只能通过 `get_goal` 工具来读**（`packages/goal/goal/README.md:140`），这与 ctx-first 的「状态在工件里、对话只是运输层」同构；dsh 的差别仅是那个「工件」恰好就是 session log 本身。

---

## ⑥ 上下文装配

**每轮确实继承完整对话历史**；被「每轮重装配」的只有 system prompt / runtime context 那一层。

- 消息体 = 全量派生历史，每 step 现取：
  - 证据：`packages/core/agent-loop/src/agent.ts:734`
    ```typescript
    const boundaryMessages = session.deriveMessages()
    for (const message of boundaryMessages) {
      if (this.frozenMessages.has(message)) continue
    ```
  - `deriveMessages()` 定义在 `packages/core/session/src/index.ts:1079`，返回**整个 surface 的派生消息数组**（`packages/core/session/src/index.ts:1077`：「@returns a fresh array of the shared, frozen derived history」）。没有「挑拣 / 按需选取 / 只带热面」的逻辑。
- system prompt 与 runtime context **每 step 重新装配**：
  - `packages/core/agent-loop/src/agent.ts:300`：`const assembly = await this.loopCtx.systemPrompt.assemble({...})`
  - `packages/core/agent-loop/src/agent.ts:452`：`const currentContext = this.loopCtx.systemPrompt.refreshContext(assembly, {...})`
  - `assemble()` 定义 `packages/core/system-prompt/src/index.ts:621`；装配结果含有序 sections + 工具声明（`packages/core/system-prompt/src/index.ts:132`）。
- 唯一接近 ctx-first「冷面指针」的机制在 runtime context 层：快照是 `<system-reminder>` 用户消息，且**后版声明作废前版**——「later snapshots start with `The following information describes your current session. It replaces earlier versions of this context, including any retained conversation summaries.`」（README 级 `packages/core/agent-loop/README.md:172`）；实现见 `packages/core/agent-loop/src/runtime-context.ts`。
- 另两个冷面：压实摘要节点（`packages/compaction/compaction/src/index.ts:113`）、spill 定位符（README 级 `packages/spill/spill/README.md:12`）。

- 基线归位：**chat-first**
- 基线兼容性：**包袱（依赖对话连续性，学了反引漂解）** —— 消息体每轮全量继承（`packages/core/agent-loop/src/agent.ts:734`），ctx-first 的「每轮重装配＝热面证据＋冷面指针」纪律**只落在 system prompt / runtime context 层**，从未落到消息体层；照搬会让轮与轮之间的唯一状态载体退化成对话历史本身。

---

## 基线兼容性总表

| 问 | 归位 | 兼容性 | 理由 |
|---|---|---|---|
| ① 主循环骨架 | 底子无关纯机制 | 纯机制可移植 | 三层嵌套 driver→turn→step→attempt（`packages/core/agent-loop/src/agent.ts:276`/`:350`/`:450`）是纯结构；但「轮」只能靠再灌一条提示续跑（`packages/goal/goal-round-driver/src/index.ts:190`），带 chat-first 味。 |
| ② 打回/重试 | 底子无关纯机制 | 纯机制可移植 | 判定权全在 waterfall 监听器（`packages/core/agent/src/runtime-types.ts:139`/`:149`），循环只执行；但三个拒绝面都不产出客观「闸未过」事实。 |
| ③ 停机判据 | chat-first | 包袱（依赖对话连续性，学了反引漂解） | 「完成」只有模型自报（`packages/core/agent-loop/src/agent.ts:593`、`packages/goal/tool-goal/src/index.ts:294`），仓内明写无独立评估器（`packages/goal/goal-round-driver/README.md:125`），全局 token/金额预算未找到（`packages/goal/goal-round-driver/README.md:128` 反证）。 |
| ④ 失败信息进下轮 | 底子无关纯机制 | 纯机制可移植 | 携带策略与基线正交；dsh 独有可抄点是「模型请求失败只留证不喂模型」（`packages/core/agent-loop/src/agent.ts:533` 对比 `:588`）。 |
| ⑤ 长程支撑 | ctx-first | 纯机制可移植 | checkpoint/resume/子代/压实四件齐全（`packages/session/session-checkpoint-policy/src/index.ts:79`、`packages/core/agent-loop/src/index.ts:800`、`packages/subagent/subagent/README.md:49`、`packages/compaction/compaction/src/index.ts:119`），且目标状态住在严格重放的事件投影而非对话记忆（`packages/goal/goal/README.md:72`、`:140`）。 |
| ⑥ 上下文装配 | chat-first | 包袱（依赖对话连续性，学了反引漂解） | 每轮全量继承派生历史（`packages/core/agent-loop/src/agent.ts:734` + `packages/core/session/src/index.ts:1079`），重装配只覆盖 system prompt / runtime context 层（`packages/core/agent-loop/src/agent.ts:300`、`:452`）。 |

---

## 本仓检索足迹（证明找过哪里）

**目录/包级**
- `ls packages/`（61 个包）、`ls apps/`、`ls native/`、`ls python/`、`find . -type d`（排除 `node_modules`、`.git`）
- `packages/core/`、`packages/core/agent-loop`、`packages/core/agent`、`packages/core/session`、`packages/core/system-prompt`、`packages/session/`、`packages/compaction/`、`packages/goal/`、`packages/guard/`、`packages/subagent/`、`packages/team/`、`packages/llm/`、`packages/interaction/`、`packages/deliverables/`、`packages/spill/`、`packages/jobs/`、`packages/experimental/` 逐个 `ls`

**逐文件精读（源码）**
- `packages/core/agent-loop/src/agent.ts`（751 行，分 4 段读完）
- `packages/core/agent-loop/src/inbox.ts`、`packages/core/agent-loop/src/index.ts`、`packages/core/agent/src/runtime-types.ts`、`packages/core/agent/src/model-selection.ts`
- `packages/core/session/src/types.ts`（196–241 行）、`packages/core/session/src/index.ts`（1071–1090 行）
- `packages/core/system-prompt/src/index.ts`（120–140、610–640 行）
- `packages/goal/goal-round-driver/src/index.ts`（grep 窗口 176–256、378–452 行）
- `packages/goal/tool-goal/src/index.ts`（grep 窗口 284–301 行）
- `packages/guard/repeat-tool-reminder/src/index.ts`（全文 234 行）
- `packages/guard/timeout-policy/src/index.ts`（全文 81 行）
- `packages/llm/llm-retry/src/index.ts`（196–258 行）、`packages/llm/llm-retry/src/types.ts`（全文）
- `packages/session/session-checkpoint-policy/src/index.ts`（全文 83 行）
- `packages/compaction/compaction/src/index.ts`（grep 窗口 60–191 行）、`packages/compaction/compaction-basic/src/config.ts`（grep 窗口 21–208 行）
- `packages/experimental/auto-review/src/index.ts`（1–120 行）

**README 级交叉佐证**
- `README.md`、`packages/core/agent-loop/README.md`、`packages/goal/goal-round-driver/README.md`、`packages/goal/goal/README.md`、`packages/goal/tool-goal/README.md`（部分）、`packages/guard/repeat-tool-reminder/README.md`（未读，仅源码注释）、`packages/interaction/user-approval/README.md`、`packages/subagent/subagent/README.md`、`packages/spill/spill/README.md`、`packages/deliverables/README.md`、`packages/core/session/README.md`、`packages/jobs/tool-jobs/README.md`、`packages/goal/goal-round-driver/README.md`

**grep 模式**
- `max_turns|maxTurns|max_iterations|maxIterations|max_steps|maxSteps`（全 `packages/`）
- `while|for \(|async \*|private async|async turn|async step`（`packages/core/agent-loop/src/agent.ts`）
- `TurnEndReason`（`packages/core/session/`）
- `RequestErrorAction|PreStepDecision`（`packages/core/agent/src/`）
- `ResolvedRetryPolicy|retryPolicy|maxRetries|retryDelay`（`packages/llm/src` → 路径不存在，改用 `packages/llm/llm-retry/src/`）
- `roundsStarted|maxGoalRounds|round-limit|reject|blocked`（`packages/goal/goal-round-driver/src/index.ts`）
- `blockedCount|maxBlocked|block\(|consecutive`（`packages/goal/tool-goal/src/index.ts`）
- `budget`（全 `packages/`，limit 25）
- `threshold|contextWindow|ratio`（`packages/compaction/compaction-basic/src/`）
- `deriveMessages`（`packages/core/session/src/`）
- `assemble\(|interface PromptAssembly`（`packages/core/system-prompt/src/`）
- `auto-review|autoReview|review-denial|denial`（全 `packages/`，194 命中后收窄到 `packages/*/*/src`）
- `decompos|child|fork|independent|subtask`（`packages/subagent/subagent/README.md`）
- `deny|denied|reject|ask`（`packages/interaction/user-approval/README.md`）
- `hasPending|nextStep|get nextTurn`（`packages/core/agent-loop/src/inbox.ts`）
- `repeat|pre-step|reject`（`packages/guard/repeat-tool-reminder/src/index.ts`）
- `projection|state|durable|session event`（`packages/goal/goal/README.md`）

**git**
- `git -C <vendor> rev-parse HEAD` → `39163dd30f703a79079e2d2446545cff3c453738`（与指派一致）

**未做（只读约束）**：未安装依赖、未构建、未运行任何脚本或测试、未修改 vendor 仓任何文件；本仓只新增本文件。
