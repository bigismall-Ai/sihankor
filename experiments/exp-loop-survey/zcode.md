# zcode（zai-org/ZCode）· 六问对表卡

- 仓：https://github.com/zai-org/ZCode ｜ license：Apache-2.0（仓 LICENSE 首行「Apache License / Version 2.0, January 2004」）｜ clone hash：`fec975905a2abd4c07e35c40d51fa097a2258ec9` ｜ clone 日期：2026-11-17
- 取件级别：**源码抽样**（仓大，只调 CLI/runtime 相关目录：`apps/zcode-cli/packages/core/src/` 的 `runtime/methods/`、`agent/`、`subagent/`、`context/`、`memory/`；以及 `apps/zcode-cli/packages/contracts/src/tools/target.ts`）。
  - ①源码抽样（精读）｜②源码抽样｜③源码抽样（精读）｜④源码抽样｜⑤源码抽样｜⑥源码抽样（精读）

> **本卡第一结论（先看这条）**：**zcode 的真环在 `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts`**，不在 `packages/services/src/zcode-agent/zcodeAgentService.ts`——后者是**进程编排＋会话谱系遍历器**（它 spawn 子进程、管 session 事件与 lineage），不是 agent 环。上一轮侦察怀疑的 `zcodeAgentService.ts:3948` 属后者，已回树核过，不作环证据。

---

## ① 主循环骨架

**一层主循环（turn 内的 model roundtrip 循环）＋ 一层状态机（Turn Machine）。没有独立的「评估环」文件，但有一个独立的「目标完成裁判」（见 ③ 层 D）。**

- 证据：`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:67`
  ```typescript
  export async function runRegularTurnLoop(
    this: AgentRuntimeInternal,
    state: RegularTurnLoopState,
  ): Promise<void> {
    while (true) {
  ```
- 每次迭代＝「准备请求 → 跑一次模型 → 收口/继续」：请求准备 `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:191`–`:197`（`prepareRuntimeProviderRequest`）、模型步 `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:252`（`runModelBackedTurnStep`）、出口 `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:264`
  ```typescript
  if (result === "break") {
    break;
  }
  ```
- **状态机与环分立**：`apps/zcode-cli/packages/core/src/agent/turn-machine.ts:39`–`:60`（`TurnMachine` 接口：`start` / `startModelRequest` / `receiveModelResponse` / `scheduleTools` / `completeTool` / `queuePendingInput` / `requestPermission` / `resolvePermission` …），环在 `:234` 处把它推进（`state.turnMachine = new TurnMachineImpl(state.turnMachine.startModelRequest(...))`）。
- **子代理环**另在 `apps/zcode-cli/packages/core/src/subagent/runner.ts`（子运行时）；子代理的 turn 上限在 `apps/zcode-cli/packages/core/src/runtime/methods/subagent.ts:340`（`maxTurns: request.maxTurns ?? this.config.subagents?.maxTurns ?? 4`）。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— 「环」与「状态机」分离（`apps/zcode-cli/packages/core/src/agent/turn-machine.ts:39`）是纯结构；但环的每轮输入是「会话历史 entries 的投影」，chat-first 味在 ⑥ 展开。

---

## ② 打回/重试

**三条面，其中一条是 zcode 最独特的东西：目标完成裁判把「没做完」重新打回续跑。**

**面 A：模型流失败重试（Start Plan 准入忙）**

- 证据：`apps/zcode-cli/packages/core/src/runtime/methods/turn-model-step.ts:383`
  ```typescript
  const recoveryAttempt = beginStartPlanBusyAdmissionRetryAttempt(state);
  this.logger?.warn("Main turn retrying after Start Plan admission busy", {
  ```
  （重试延迟由 `getStartPlanBusyAdmissionRetryDelayMs` 给，`apps/zcode-cli/packages/core/src/runtime/methods/turn-model-step.ts:370`；放弃面 `createStartPlanBusyAutoRetryExhaustedError`，`:65`。）

**面 B：压实失败重试（同一 operation 内最多 3 次）**

- 证据：`apps/zcode-cli/packages/core/src/runtime/methods/compact-active.ts:795`（「这里在同一个 operation 上发 retrying，直到第 3 次仍失败才写最终 failed」）、`:803`（`event: "compact.auto.retrying"`）、`:474`（媒体过大时剥离媒体重试 `compact.request.media_too_large.retry`）。

**面 C：目标完成裁判不通过 → 自动续跑（真正的「打回」）**（详见 ③ 层 D）

- 证据：`apps/zcode-cli/packages/core/src/runtime/methods/target-completion-verification.ts:62`
  ```typescript
  if (!verification.passed) {
    return {
      target: input.target,
      verification,
    };
  }
  ```
  即「未通过」不是停机，而是**交回续跑循环**（`apps/zcode-cli/packages/core/src/runtime/methods/target-continuation-loop.ts:50` 起 `continueActiveTargetLoop`）。

- 基线归位：**底子无关纯机制**（A、B）／**ctx-first（部分）**（C）
- 基线兼容性：**纯机制可移植** —— 面 C 的结构（独立裁判 → 判决 → 继续或收口）正是我们要的形状；**但裁判本体是 LLM，且失败处置是 fail-open**（见 ③ 层 D 的基线归位），照搬须带改造。

---

## ③ 停机判据（主菜）

**分五层，逐层列全。**

### 层 A — 环的出口（只有两个）

- 1. **`result === "break"`** — `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:264`
- 2. **自动化创建上限命中 → 只准再跑一轮纯文本** — `apps/zcode-cli/packages/core/src/runtime/methods/turn-stop.ts:186`
  ```typescript
  if (state.automationCreateLimitReached) {
    // 上限命中后只允许这一轮纯文本说明。跳过 guide 和 Stop hook，避免它们再次
    // 触发模型请求，把已经关闭工具的 turn 延长成新的恢复循环。
  ```
  该标志置位点：`apps/zcode-cli/packages/core/src/runtime/methods/turn-tools.ts:275`；命中后工具面直接清空：`apps/zcode-cli/packages/core/src/runtime/methods/turn-tool-visibility.ts:14`。

### 层 B — 收口面（`turn-stop.ts`）

- 3. **纯文本回复 + guide 续跑** → `continue`（不是停机） — `apps/zcode-cli/packages/core/src/runtime/methods/turn-stop.ts:205`–`:211`
- 4. **Stop hook 要求继续** → `continue`（带 `stopHookContinuationCount` 计数） — `apps/zcode-cli/packages/core/src/runtime/methods/turn-stop.ts:212`–`:234`
- 5. **无人续跑 → 最终 break** — `apps/zcode-cli/packages/core/src/runtime/methods/turn-stop.ts:253`

### 层 C — 预算/容量类

- 6. **总 token 预算 15,000,000（提醒式，不是硬停）** — `apps/zcode-cli/packages/core/src/context/total-tokens.ts:2`（`export const TOTAL_TOKENS_BUDGET = 15_000_000;`）；计数 `apps/zcode-cli/packages/core/src/runtime/helpers/total-tokens-budget.ts:37`（`consumeTotalTokensBudget`）、`:41`（`remaining: Math.max(0, TOTAL_TOKENS_BUDGET - used)`）；触发方式＝往历史里写一条系统提醒附件：`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:438`–`:449`。
- 7. **连续「快速回填」熔断**（连续压实但工具轮没长进＝空转） — `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop-state.ts:24`–`:25`（`RAPID_REFILL_TOOL_TURN_THRESHOLD = 3`、`MAX_CONSECUTIVE_RAPID_REFILLS = 3`）、`:192`（`shouldBlock: consecutiveRapidRefills >= MAX_CONSECUTIVE_RAPID_REFILLS`）；触发即抛错收口：`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:168`–`:175`。
- 8. **上下文超限 → 自动压实 / 微压实** — `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:144`（`microcompactIfNeeded`）、`:153`（`autoCompactIfNeeded`，`CompactReason.ContextLimit`）。
- 9. **压实后仍超限 → 报错** — `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:169`（`createCompactRapidRefillError`）。

### 层 D — **目标完成裁判（Goal Completion Verification）** ← 本仓最重的一块

- 证据：`apps/zcode-cli/packages/core/src/runtime/methods/target-completion-verification.ts:41`（`verifyActiveTargetCompletionForContinuation`）、`:49`（配置开关 `targetCompletionVerification?.enabled === false` 即整个面关闭）、`:51`（目标非 `active` 即不验）、`:69`–`:74`（**通过了才把目标状态改成 `complete`**）。
- 判决解析：`apps/zcode-cli/packages/contracts/src/tools/target.ts:289`（`parseGoalCompletionVerificationText`）、`:301`（`const passed = parsed.passed === true;`）。
- **fail-open（重要）**：`apps/zcode-cli/packages/contracts/src/tools/target.ts:293`
  ```typescript
  if (!parsed) {
    // verifier 是 goal 完成闸门，但 provider 偶发坏 JSON 属于裁判链路故障；
    // 按产品语义 fail-open，避免已经交付的 goal 被格式错误卡在继续迭代。
    return failOpenGoalCompletionVerification(
  ```
  即：**裁判坏输出 → 放行（当完成）**。对照我们的 fail-closed 纪律，这是**反向**的。
- 目标续跑环：`apps/zcode-cli/packages/core/src/runtime/methods/target-continuation-loop.ts:50`–`:58`（`continueActiveTargetLoop`）。

### 层 E — 人工/生命周期

- 10. **权限 ask 需人工裁决**（permission-flow 循环 `apps/zcode-cli/packages/core/src/tool/executor/permission-flow.ts:166`）；无人时 fail-closed（`apps/zcode-cli/packages/core/src/runtime/methods/turn-stop.ts:217` 附近的 unattended 分支与 `permission.ts` 同族逻辑见 opencode 卡 ③ 面 C——zcode 侧对应 `apps/zcode-cli/packages/core/src/runtime/permission-full-access.ts`）。
- 11. **turn 中止** — `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:72`（`throwIfTurnAborted`）。
- 12. **子代理轮数上限 4（默认）** — `apps/zcode-cli/packages/core/src/runtime/methods/subagent.ts:340`；子代理并发/时频上限：`apps/zcode-cli/packages/core/src/runtime/types.ts:163`（`subagents.maxTurns`）、并发与每小时生成数见 `apps/zcode-cli/packages/core/src/subagent/runner.ts`。

### 未找到（检索面写明）

- **「验收命令跑绿」式停机**：未找到。检索 `apps/zcode-cli/packages/core/src/` grep `acceptance|acceptanceCommand|exitCode|test_command|verifyCommand`（命中只有目标裁判 `target-completion-verification.ts` 与 workflow 脚本面，无「跑外部命令判过」的停机面）。
- **硬性全局 token 停机**：未找到——15,000,000 的预算是**提醒式**（`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:438`–`:449` 写系统提醒附件），不是停机判据。

- 基线归位：**chat-first**
- 基线兼容性：**部分可移植（须改造）／目标裁判这层是包袱** —— 「目标未完成 → 自动续跑，裁判独立于执行环」这个**形状**与 ctx-first 同向；但两处必须改：①裁判是 LLM 不是验收命令；②**fail-open**（`apps/zcode-cli/packages/contracts/src/tools/target.ts:293`–`:298`）与我们的 fail-closed 相反——照搬会把「裁判坏了」变成「算完成」，正是我们要防的漂解。

---

## ④ 失败信息进下轮

1. **工具结果与工具错误都作为 `tool` 角色消息进历史** — `apps/zcode-cli/packages/core/src/agent/message-history.ts:606`
   ```typescript
   export function createRuntimeToolResultEntry(
     toolCallId: string, toolName: string, content: ModelMessageContent, isError: boolean,
   ): RuntimeMessageMessageEntry {
     return { message: { role: "tool", content, toolCallId, toolName, ..., isError } };
   }
   ```
   （写入口 `apps/zcode-cli/packages/core/src/agent/message-history.ts:285`、`:540`；`isError` 位随结果一起进历史。）
2. **压缩带**：压实把旧历史换成一条 compaction part＋摘要，保留段由 `apps/zcode-cli/packages/core/src/agent/compact-session.ts:23`（`compactPreservedSegmentMessages`）决定；请求前公告与摘要在同一事务写入（`apps/zcode-cli/packages/core/src/agent/compact-session.ts:14`–`:15`）。
3. **压实失败重试 3 次后写最终 failed** — `apps/zcode-cli/packages/core/src/runtime/methods/compact-active.ts:795`、`:803`。
4. **流失败重发同一份输入（不重收附件）** — `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:112`–`:113`（「Stop hook 续跑、模型降级、流恢复 … 都重发同一份输入，不收集」）。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— zcode 的「失败进下轮」是 chat-first 常规做法（错误文本直接进历史）；没有 pi-agent/mcode 那种「失败那次移出模型上下文」的纪律。

---

## ⑤ 长程支撑

1. **Checkpoint（语义耐久点）** — 压缩 part 落盘＋保留段（同事务写，`apps/zcode-cli/packages/core/src/agent/compact-session.ts:14`–`:22`）；压实时间线有 running/completed/failed 三态（`apps/zcode-cli/packages/core/src/runtime/methods/compact-active.ts:788`–`:810`）。
2. **Resume** — `apps/zcode-cli/packages/core/src/runtime/methods/hooks.ts:22`（`SessionStartSource = "startup" | "resume" | "fork" | "clear" | "compact"`）；恢复后残留的后台子进程通知被**显式收口为 discarded（留痕不静默）** — `apps/zcode-cli/packages/core/src/runtime/methods/background-notifications.ts:68`–`:69`。
3. **Subtask decomposition** — 子代理（`apps/zcode-cli/packages/core/src/subagent/runner.ts`）＋动态 workflow（`apps/zcode-cli/packages/core/src/workflow/scheduler.ts:71` 的 `while (true)`）；子代理默认 4 轮（`apps/zcode-cli/packages/core/src/runtime/methods/subagent.ts:340`）。
4. **Context compaction** — 微压实＋自动压实（`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:144`、`:153`）＋手动压实（`apps/zcode-cli/packages/core/src/runtime/methods/compact.ts`）。
5. **另有**：会话 fork/提交面 `apps/zcode-cli/packages/core/src/runtime/session-fork-commit/`；记忆（project memory）自动检索/沉淀 `apps/zcode-cli/packages/core/src/runtime/helpers/project-memory-recall.ts`、`project-memory-dream.ts`（后者自带轮数上限 `DREAM_MAX_TURNS`，`apps/zcode-cli/packages/core/src/runtime/helpers/project-memory-dream.ts:160`）。

- 基线归位：**ctx-first（部分）**
- 基线兼容性：**纯机制可移植** —— 值得抄的两条：①**恢复后残留工作被显式收口并留痕，不静默**（`apps/zcode-cli/packages/core/src/runtime/methods/background-notifications.ts:68`–`:69`）；②**项目记忆是独立面，不靠对话继承**（`apps/zcode-cli/packages/core/src/runtime/helpers/project-memory-recall.ts`）。但主消息面仍是 chat-first。

---

## ⑥ 上下文装配

**消息体＝会话 entries 的全量投影（chat-first）；冷面靠「系统提醒附件」与压实摘要。**

- 证据：`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:190`–`:197`
  ```typescript
  const requestEntries = [...state.turnRequestState.entries];
  const prepared = prepareRuntimeProviderRequest(this, {
    model: state.model, tools, registry: this.getToolRegistry(),
    entries: requestEntries, applyCacheControl: true,
  ```
  即「每轮把累积的 entries 摊成请求消息」。
- 装配顺序固定（先附件→再压实→再公告→再请求）：`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:114`–`:130`（输入附件收集）、`:142`–`:149`（微压实）、`:153`（自动压实）、`:184`（请求前公告 `appendRequestAnnouncements`）。
- **冷面指针的形态是「系统提醒附件」**（不是独立账本指针）：`apps/zcode-cli/packages/core/src/agent/message-history.ts:377`（`systemReminderAttachmentEntry`）；总 token 提醒也走这条面（`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:443`–`:446`）。
- 历史派生面：`apps/zcode-cli/packages/core/src/agent/message-history.ts:505`（`buildAssistantEntries`）、`:801`（`buildUserMessageEntries`）、`apps/zcode-cli/packages/core/src/runtime/helpers/provider-entry-origins.ts:114`（`projectIncomingMessageEntries`，投影不改 canonical history）。

- 基线归位：**chat-first**
- 基线兼容性：**包袱（依赖对话连续性，学了反漂解）** —— 每轮请求＝累积 entries 的投影（`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:190`–`:197`），ctx-first 的「每轮重装配＝热面证据＋冷面指针」只以「系统提醒附件」的形式零星出现（`apps/zcode-cli/packages/core/src/agent/message-history.ts:377`），不构成「轮与轮之间不继承对话」的纪律。

---

## 基线兼容性总表

| 问 | 归位 | 兼容性 | 理由 |
|---|---|---|---|
| ① 主循环骨架 | 底子无关纯机制 | 纯机制可移植 | 真环 `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:67`/`:71`；环与状态机分立（`apps/zcode-cli/packages/core/src/agent/turn-machine.ts:39`–`:60`）。 |
| ② 打回/重试 | 底子无关／ctx-first（部分） | 纯机制可移植 | 流重试（`apps/zcode-cli/packages/core/src/runtime/methods/turn-model-step.ts:383`）、压实重试 3 次（`apps/zcode-cli/packages/core/src/runtime/methods/compact-active.ts:795`）、裁判未过即续跑（`apps/zcode-cli/packages/core/src/runtime/methods/target-completion-verification.ts:62`）。 |
| ③ 停机判据 | chat-first | 部分可移植（须改造）／裁判层是包袱 | 出口只有 break 与自动化创建上限（`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:264`、`turn-stop.ts:186`）；token 预算是提醒式（`apps/zcode-cli/packages/core/src/context/total-tokens.ts:2`）；裁判 fail-open（`apps/zcode-cli/packages/contracts/src/tools/target.ts:293`–`:298`）与我们的 fail-closed 相反。 |
| ④ 失败信息进下轮 | 底子无关纯机制 | 纯机制可移植 | 工具结果/错误进历史（`apps/zcode-cli/packages/core/src/agent/message-history.ts:606`、`:285`）、压实保留段（`apps/zcode-cli/packages/core/src/agent/compact-session.ts:23`）、重发同一份输入（`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:112`）。 |
| ⑤ 长程支撑 | ctx-first（部分） | 纯机制可移植 | 压实 part 同事务落盘（`apps/zcode-cli/packages/core/src/agent/compact-session.ts:14`–`:22`）、resume 后残留显式收口留痕（`apps/zcode-cli/packages/core/src/runtime/methods/background-notifications.ts:68`）、子代理默认 4 轮（`apps/zcode-cli/packages/core/src/runtime/methods/subagent.ts:340`）、项目记忆独立面（`apps/zcode-cli/packages/core/src/runtime/helpers/project-memory-recall.ts`）。 |
| ⑥ 上下文装配 | chat-first | 包袱（依赖对话连续性，学了反漂解） | 每轮请求＝累积 entries 投影（`apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts:190`–`:197`）；冷面只以系统提醒附件零星出现（`apps/zcode-cli/packages/core/src/agent/message-history.ts:377`）。 |

---

## 本仓检索足迹（证明找过哪里）

**目录/包级**
- `ls`（仓根）、`ls packages/`（22 个包）、`ls apps/zcode-cli/packages/core/src/`（20 个子目录）、`ls apps/zcode-cli/packages/core/src/runtime/methods/`、`ls apps/zcode-cli/packages/core/src/agent/`、`ls apps/zcode-cli/packages/core/src/runtime/session-fork-commit/`
- 排雷记录：`packages/services/src/zcode-agent/zcodeAgentService.ts` 确认为**进程编排＋会话谱系**面（`packages/services/src/zcode-agent/zcodeAgentProcessManager.ts` 的 `spawn` 段），不作环证据。

**逐文件精读（源码）**
- `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop.ts`（grep 窗口 1–180、420–470）
- `apps/zcode-cli/packages/core/src/runtime/methods/turn-stop.ts`（grep 窗口 170–254）
- `apps/zcode-cli/packages/core/src/runtime/methods/turn-model-step.ts`（grep 窗口 60–120、360–420、560–600）
- `apps/zcode-cli/packages/core/src/runtime/methods/turn-loop-state.ts`（grep 窗口 20–30、180–195）
- `apps/zcode-cli/packages/core/src/runtime/methods/target-completion-verification.ts`（grep 窗口 1–90、195–215、265–280）
- `apps/zcode-cli/packages/core/src/runtime/methods/target-continuation-loop.ts`（grep 窗口 1–60）
- `apps/zcode-cli/packages/core/src/runtime/helpers/total-tokens-budget.ts`（全文 68 行）
- `apps/zcode-cli/packages/core/src/context/total-tokens.ts`（grep 窗口 1–12）
- `apps/zcode-cli/packages/core/src/agent/turn-machine.ts`（grep 窗口 1–60）
- `apps/zcode-cli/packages/core/src/agent/message-history.ts`（grep 窗口 40–100、185–245、330–390）
- `apps/zcode-cli/packages/core/src/agent/compact-session.ts`（grep 窗口 1–55）
- `apps/zcode-cli/packages/contracts/src/tools/target.ts`（grep 窗口 280–330）
- `apps/zcode-cli/packages/core/src/runtime/methods/subagent.ts`（grep 窗口 330–350）

**grep 模式**
- `maxSteps|max_steps|maxTurns|max_iterations|maxIterations|MAX_STEPS`（全 `packages/`）
- `while \(true\)|while \(.*\)\s*\{|for \(;;\)`（`apps/zcode-cli/packages/core/src/`）
- `targetCompletionVerification`（`apps/zcode-cli/packages/core/src/`）
- `failOpen|fail_open`（`apps/zcode-cli/packages/core/src/`、`contracts/src/`）
- `acceptance|acceptanceCommand|exitCode|test_command|verifyCommand`（`apps/zcode-cli/packages/core/src/`）
- `retry|Retry`（`apps/zcode-cli/packages/core/src/runtime/methods/`）
- `rewind|fork|resume`（`apps/zcode-cli/packages/core/src/runtime/methods/`）

**git**
- `git -C <vendor> rev-parse HEAD` → `fec975905a2abd4c07e35c40d51fa097a2258ec9`（与名册一致）

**未做（只读约束）**：未安装依赖、未构建、未运行任何脚本或测试、未修改 vendor 仓任何文件；本仓只新增本文件。
