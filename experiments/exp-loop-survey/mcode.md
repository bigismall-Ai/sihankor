# mcode（MiniMax-AI/minimax-code）· 六问对表卡

- 仓：https://github.com/MiniMax-AI/minimax-code ｜ license：MIT（仓 LICENSE 首行「MIT License / Copyright (c) 2026 MiniMax Code」）｜ clone hash：`3c21163c85a9684030cb147bfef48c6284fa3c46` ｜ clone 日期：2026-11-17
- 取件级别：**源码抽样**（`packages/agent-core/src/pi-turn-runner/` 全 18 文件按需精读；`packages/agent-modules/goal/`、`context-manager/`、`runaway-guard/` 按 grep 窗口精读；`packages/tui/src/application/run-coordinator.ts` 精读）。
  - ①源码抽样（精读）｜②源码抽样｜③源码抽样（精读）｜④源码抽样｜⑤源码抽样（⑥源码抽样）

> **本卡第一结论（先看这条）**：**mcode 的主循环不是自研的**——`packages/agent-core/package.json:73` 依赖 `@earendil-works/pi-agent-core`（即 pi-mono 的 `packages/agent`），主循环由该依赖的 `Agent` 承担；mcode 自研的是**回合外壳**（turn wrapper）：事件桥、钩子、重试、压实、目标（goal）账与裁判。故本卡的「①主循环骨架」必须与 pi-agent 卡对读。

---

## ① 主循环骨架

**两层：外层＝mcode 回合外壳，内层＝pi-agent-core 的 Agent 环。**

- 证据：`packages/agent-core/src/pi-turn-runner/agent.ts:157`
  ```typescript
  export async function runAgent(
    agent: Agent, turn: turnState, convergeAtIdle?: () => Promise<void>,
  ): Promise<TurnTerminationReason | undefined> {
    const startMode = turn.input.startMode ?? 'prompt';
    if (startMode === 'continue') { await agent.continue(); }
    else { await agent.prompt([...]); }
  ```
- Agent 实例的构造在 `packages/agent-core/src/pi-turn-runner/agent.ts:37`（`newAgent`）：`initialState` 装 `systemPrompt`/`model`/`tools`/`messages`，`convertToLlm` 走 mcode 自己的出站投影（`packages/agent-core/src/pi-turn-runner/outbound-message-normalizer.js` 对应源文件 `outbound-message-normalizer.ts`）。
- **mcode 回合外壳**：`newTurn` — `packages/agent-core/src/pi-turn-runner/turn.ts:140`；钩子矩阵在 `packages/agent-core/src/pi-turn-runner/turn.ts:237`–`:247`（`beforeLLM` / `onLLMPrepared` / `afterLLM` / `beforeTool` / `onToolExecutionStart` / `afterTool` / `onHistory` / `onStepEnd`）。
- 回合驱动与终局判定：`packages/agent-core/src/pi-turn-runner/pi-turn-runner.ts:151`（`emitRunning`）→ `:226`（`runAgent`）→ `:240`（`emitTerminal`）。
- **终止理由三态**：`packages/agent-core/src/event-bridge/types.ts:90`
  ```typescript
  export type TurnTerminationReason =
    | { kind: 'completed' }
    | { kind: 'aborted' }
    | { kind: 'failed'; message: string; error?: RuntimeProtocolError };
  ```

**内层真环在依赖里**，且 **mcode 把 pi-mono 整仓 vendored 进自己的树**（`third_party/pi-mono/`）——所以环在 mcode 仓内可直接指到：
- 证据（mcode 仓内）：`third_party/pi-mono/packages/agent/src/agent-loop.ts:186`（外层 `while (true)`）、`:190`（内层 `while (hasMoreToolCalls || pendingMessages.length > 0)`）。
- **版本分叉（如实记）**：mcode vendored 的是 pi-mono 的**较早快照**（与 pi-mono HEAD 的 `packages/agent/src/agent-loop.ts` 逐行 diff 约 1106 行差异，环行号也差 2 行：上游 `:188`/`:192` ↔ mcode 内 `:186`/`:190`）。故 mcode 的环**不能直接照抄 pi-mono HEAD 的行号**。
- 见 pi-agent 卡 ①（上游版）。

- 基线归位：**底子无关纯机制**（外壳＋内环分层是纯结构）
- 基线兼容性：**纯机制可移植** —— mcode 的外壳把「钩子接缝」做成了显式矩阵（`packages/agent-core/src/pi-turn-runner/turn.ts:237`–`:247`），这与 dsh 的 waterfall 接缝同构；但内层仍是 chat-first 消息累积（见 ⑥）。

---

## ② 打回/重试

**三条面：物理重试、恢复性重发、输出截断重发。**

**面 A：物理重试（同一逻辑调用内的多次物理尝试）**

- 证据：`packages/agent-core/src/pi-turn-runner/llm-retry.ts:46`（`maxRetries: 5`）、`:206`（`while (requestAttempt <= policy.maxRetries + 1)`）、`:283`（`if (requestAttempt > policy.maxRetries || retryDeadlineExceeded)` → 放弃）。
- 作用域隔离：agent 调用与压实调用分两条流（`packages/agent-core/src/pi-turn-runner/turn.ts:182`–`:188`，`mainStreamFn` 用 scope `'agent'`，`auxiliaryStreamFn` 用 scope `'compaction'`）。

**面 B：恢复性重发（hook 修好了失败响应 → 从同一 transcript 继续）**

- 证据：`packages/agent-core/src/pi-turn-runner/agent.ts:135`
  ```typescript
  /**
   * Pi ends its loop on a provider error, so a response an afterLlmCall hook
   * recovered from (already removed from the transcript) is repeated here by
   * continuing from the same transcript.
   */
  ```
  实现 `packages/agent-core/src/pi-turn-runner/agent.ts:140`–`:155`（`repeatRecoveredRequest` → `agent.continue()`）。

**面 C：输出 token 截断 → 最多 3 次改写重发**

- 证据：`packages/agent-modules/context-manager/src/output-limit.ts:11`（`export const DEFAULT_OUTPUT_LIMIT_MAX_RETRIES = 3`）、`:60`–`:63`（`decideOutputLimitRecovery`）、`:14`–`:17`（改写提示词原文）。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— 面 B 的「失败响应已被移出 transcript，重发时从同一 transcript 继续」与 pi-agent 的「失败那次持久化抹出模型上下文」同源，是六家里少见的「失败不进下一轮上下文」实现。

---

## ③ 停机判据（主菜）

**mcode 的停机判据分两层：回合层（三态）＋ 宿主/目标层（步数、目标状态、token 预算、目标裁判）。**

### 层 A — 回合终局三态

- 证据：`packages/agent-core/src/event-bridge/types.ts:90`–`:93`（`completed` / `aborted` / `failed`）；产出点 `packages/agent-core/src/pi-turn-runner/agent.ts:177`–`:186`（`signal.aborted` → `aborted`；`agent.state.errorMessage` → `failureReason`）。
- 内层（pi 环）理由见 pi-agent 卡 ③。

### 层 B — 步数上限（**宿主层执行，不是内核层**）

- 证据：`packages/tui/src/application/run-coordinator.ts:274`
  ```typescript
  if (request.policy?.maxSteps !== undefined && completedAssistantSteps >= request.policy.maxSteps) {
    status = 'limit_exceeded';
    await this.stopActive(activeRun, 'limit');
    break;
  }
  ```
- CLI 侧同名参数：`packages/code-sdk/src/args.ts:50`（`--max-steps`）、`:92`（必须正整数）。

### 层 C — 目标（Goal）生命周期判据 ← **本仓最值得抄的一块**

- 状态集：`packages/agent-modules/goal/src/types.ts:45`（`'budget_limited'` 等）、`:113`–`:115`（三种 budget_limited 原因：`token` / `main_turn` / `active_time`）。
- token 预算的原子翻转：`packages/agent-modules/goal/src/types.ts:22`–`:23`（「`budget_limited` when `tokensUsed + delta >= tokenBudget`. Mirrors codex `accounting.rs` UPDATE that flips status atomically with the …」）。
- 状态终局集合：`packages/agent-modules/goal/src/types.ts:227`–`:236`（`complete` / `blocked` / `budget_limited` / `usage_limited` 全部停止自动续跑）。
- 自动续跑的触发集：`packages/agent-modules/goal/src/types.ts:184`（`isContinuationStatus`）。
- 预算耗尽的收口提示：`packages/agent-modules/goal/src/budget-limit.ts:17`–`:19`（`DEFAULT_BUDGET_LIMIT_TEMPLATE`）。

### 层 D — **独立目标裁判（子代理 verifier）** ← 六家最接近「验收闸」的一家

- 证据：`packages/agent-modules/goal/src/verification/subagent.ts:67`–`:70`
  ```typescript
  /**
   * Readonly verifier child adapter. The child can only return untrusted text;
   * this boundary maps its verdict onto the Goal verdict domain and leaves every
   * Goal transition to host settlement.
   */
  ```
- 证据：`packages/agent-modules/goal/src/verification/subagent.ts:62`–`:63`（`MAX_REASON_CHARS = 4_000`、`MAX_MISSING_ITEMS = 10`）、`:64`–`:65`（`SCHEMA_RETRY_INSTRUCTION`：上一轮没给出可解析判决时要求重发 `VERDICT: <PASS|FAIL|PARTIAL>`）、`:76`（`maxTurns`）、`:108`–`:109`（物理重跑上限 2 次：第一次不带重试指令、第二次带）。
- 裁判路线选择：`packages/agent-modules/goal/src/verification/verification-policy.ts:18`（`verificationModeForRoute`）。
- 证据简报面：`packages/agent-modules/goal/src/verification/evidence-brief.ts`、`packages/agent-modules/goal/src/verification/transcript-window.ts`（裁判只看一段窗口，不是全量历史）。

### 层 E — 失控守卫（runaway guard）

- 证据：`packages/agent-modules/runaway-guard/src/state.ts:35`（`maxOccurrences: number`）、`:40`（`clearDetectionStreaks`）、`:50`（`recordMaxOccurrences`）、`:59`（`snapshotTurnSummary`）、`:101`（`newShadowState`）；指纹层 `packages/agent-modules/runaway-guard/src/fingerprint.ts`；提醒层 `packages/agent-modules/runaway-guard/src/reminder.ts`。

### 未找到（检索面写明）

- **「验收命令跑绿」式停机**：未找到。检索 `packages/agent-core/`、`packages/agent-modules/` 全域 grep `acceptance|acceptanceCommand|exitCode|test_command|verifyCommand`（命中只有 goal 的 **LLM 子代理裁判**，没有「跑一条外部命令判过」的面）。

- 基线归位：**ctx-first（部分）**
- 基线兼容性：**纯机制可移植** —— 目标状态住在 store（`packages/agent-modules/goal/src/store-port.ts:240`–`:241`），模型只能通过 `create_goal` / `update_goal` / `get_goal` 工具读写（`packages/agent-modules/goal/src/tool-defs.ts:23`、`:49`），且**模型的状态写入不得自行完成目标**（`packages/agent-modules/goal/src/store-port.ts:50`：「A model status write must not complete …」）；裁判子代理只能返回**不可信文本**、由宿主结算（`packages/agent-modules/goal/src/verification/subagent.ts:67`–`:70`）——这两条与 ctx-first 同向。**但裁判本体仍是 LLM，不是验收命令**，照搬时只可取「不可信输出→宿主结算」这条纪律，不可取「LLM 判绿＝完成」。

---

## ④ 失败信息进下轮

1. **孤儿工具结果在出站时被剔除**：证据 `packages/agent-core/src/pi-turn-runner/agent.ts:41`–`:50`（`projectAgentMessagesForModel` → `outbound.removedCount > 0` 时记 warn「removed orphan tool results from provider-bound history」）。
2. **恢复性失败：失败响应被移出 transcript 后重发**（见 ② 面 B）——失败那次**不进下一轮上下文**：`packages/agent-core/src/pi-turn-runner/agent.ts:135`–`:138`。
3. **截断响应改写重发**：最多 3 次（`packages/agent-modules/context-manager/src/output-limit.ts:11`、`:60`–`:63`）。
4. **历史落盘**：回合结束统一 flush 尾部（`packages/agent-core/src/pi-turn-runner/pi-turn-runner.ts:238`：`await history.flushTail()`）。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— mcode 与 pi-agent 一致：**失败那次不进模型上下文**；差别在 mcode 把它做成「出站投影时剔除」（`packages/agent-core/src/pi-turn-runner/agent.ts:41`），pi-agent 做成「会话树上的持久化编辑」（`packages/coding-agent/src/core/agent-session.ts:1336`）——**后者更贴 ctx-first**（留痕可重放）。

---

## ⑤ 长程支撑

1. **Checkpoint（语义耐久点）** — 目标与回合状态落在 store（`packages/agent-modules/goal/src/store-port.ts:240`：`Create a new goal for sessionId with status: 'active'`），更新带**乐观并发**（`packages/agent-modules/goal/src/store-port.ts:38`–`:50`：`status`/`objective`/`tokenBudget` 的 patch 必须带 `expected_goal_id`/`expected_updated_at`）。
2. **Resume / fork** — `packages/agent-modules/goal/src/store-port.ts:120`（`stale` 判定与 `goal_status` 原因）；子代理可续跑（`packages/agent-modules/goal/src/verification/subagent.ts:113` 起的 `options.execution.run` 带 `attempt`）。
3. **Subtask decomposition** — 子代理（verifier 子代理即其一种），带独立 `maxTurns`（`packages/agent-modules/goal/src/verification/subagent.ts:76`、`:117`）；配置面 `packages/config/src/goal-config.ts:46`、`:170`–`:171`（`goal.subagent.maxTurns`）。
4. **Context compaction** — `packages/agent-modules/context-manager/src/manager.ts:220`–`:265`：算出可压段 `compactedMessages`（`:251`）、保留尾部、`:279` 把压实结果写成 `compactionSummary` 角色消息（`:513`：「return { role: 'compactionSummary' …」）；低于阈时不压（`:220`：`reason: shouldCompact ? undefined : 'context_manager_below_threshold'`）。

- 基线归位：**ctx-first（部分）**
- 基线兼容性：**纯机制可移植** —— 值得抄的是「**状态更新带乐观并发契约**」（`packages/agent-modules/goal/src/store-port.ts:38`–`:50`）与「**压实摘要作为独立角色消息留在历史里**」（`packages/agent-modules/context-manager/src/manager.ts:513`）；差别在压实摘要仍躺在对话历史里，不是独立账本。

---

## ⑥ 上下文装配

**消息体＝全量累积（内层 pi 环）；外层只做「压缩＋摘要消息」。**

- 内层：pi-agent-core 的 `Agent` 持有 `state.messages`，mcode 只在出站时投影（`packages/agent-core/src/pi-turn-runner/agent.ts:37`–`:50`）。
- 外层：`packages/agent-modules/context-manager/src/manager.ts:220`–`:265`——压实计划只压「边界之前」的一段（`:234`–`:235` 不足 `minMessagesToCompact` 就不压），保留尾部原文，摘要以 `compactionSummary` 角色入历史（`:513`）。
- 请求前的算子：`packages/agent-core/src/pi-turn-runner/assembly-fingerprint.ts`（装配指纹，防重复装配）。
- 冷面指针：除 `compactionSummary` 外未见独立「冷面文件/账本指针」机制。

- 基线归位：**chat-first**
- 基线兼容性：**包袱（依赖对话连续性，学了反漂解）** —— 下一轮上下文＝上一轮消息累积＋一条压实摘要（`packages/agent-modules/context-manager/src/manager.ts:513`），**没有「热面证据＋冷面指针」的每轮重装配**；ctx-first 的纪律在 mcode 只体现为「目标状态在 store、不在对话里」，消息面仍是 chat-first。

---

## 基线兼容性总表

| 问 | 归位 | 兼容性 | 理由 |
|---|---|---|---|
| ① 主循环骨架 | 底子无关纯机制 | 纯机制可移植 | 外壳（`packages/agent-core/src/pi-turn-runner/turn.ts:140`）＋内环（mcode 仓内 vendored：`third_party/pi-mono/packages/agent/src/agent-loop.ts:186`/`:190`；上游 pi-mono `:188`/`:192`）两层；钩子矩阵显式（`turn.ts:237`–`:247`）。 |
| ② 打回/重试 | 底子无关纯机制 | 纯机制可移植 | 物理重试 5 次（`packages/agent-core/src/pi-turn-runner/llm-retry.ts:46`、`:206`）、恢复性重发（`agent.ts:135`–`:155`）、截断改写 3 次（`packages/agent-modules/context-manager/src/output-limit.ts:11`）。 |
| ③ 停机判据 | ctx-first（部分） | 纯机制可移植 | 回合三态（`packages/agent-core/src/event-bridge/types.ts:90`）＋宿主步数上限（`packages/tui/src/application/run-coordinator.ts:274`）＋目标状态机与 token 预算（`packages/agent-modules/goal/src/types.ts:45`、`:22`）＋**独立子代理裁判**（`packages/agent-modules/goal/src/verification/subagent.ts:67`–`:70`）；但裁判是 LLM 不是验收命令（检索面见 ③ 末）。 |
| ④ 失败信息进下轮 | 底子无关纯机制 | 纯机制可移植 | 孤儿工具结果出站剔除（`packages/agent-core/src/pi-turn-runner/agent.ts:41`–`:50`）；失败响应移出 transcript 后重发（`:135`–`:138`）；历史统一 flush（`packages/agent-core/src/pi-turn-runner/pi-turn-runner.ts:238`）。 |
| ⑤ 长程支撑 | ctx-first（部分） | 纯机制可移植 | 目标 store＋乐观并发（`packages/agent-modules/goal/src/store-port.ts:240`–`:241`、`:38`–`:50`）、子代理带 maxTurns（`packages/agent-modules/goal/src/verification/subagent.ts:76`）、压实摘要入史（`packages/agent-modules/context-manager/src/manager.ts:513`）。 |
| ⑥ 上下文装配 | chat-first | 包袱（依赖对话连续性，学了反漂解） | 消息全量累积＋一条 `compactionSummary`（`packages/agent-modules/context-manager/src/manager.ts:220`–`:265`、`:513`），无「热面证据＋冷面指针」的每轮重装配。 |

---

## 本仓检索足迹（证明找过哪里）

**目录/包级**
- `ls`（仓根）、`ls packages/`（19 个包）、`ls packages/agent-core/src/pi-turn-runner/`（18 文件）、`ls packages/agent-modules/`（13 模块）、`ls packages/agent-modules/goal/src/`、`ls packages/agent-modules/goal/src/verification/`、`ls packages/agent-modules/context-manager/src/`、`ls packages/agent-modules/runaway-guard/src/`

**逐文件精读（源码）**
- `packages/agent-core/src/pi-turn-runner/agent.ts`（全文 203 行）
- `third_party/pi-mono/packages/agent/src/agent-loop.ts`（grep 窗口 180–195 行；与 pi-mono HEAD 逐行 diff）
- `packages/agent-core/src/pi-turn-runner/turn.ts`（grep 窗口 140–260）
- `packages/agent-core/src/pi-turn-runner/llm-retry.ts`（grep 窗口 30–120、190–340）
- `packages/agent-core/src/pi-turn-runner/pi-turn-runner.ts`（grep 窗口 120–260）
- `packages/agent-core/src/event-bridge/types.ts`（grep 窗口 85–100）
- `packages/agent-modules/goal/src/verification/subagent.ts`（grep 窗口 60–130）
- `packages/agent-modules/goal/src/types.ts`（grep 窗口 10–60、100–240）
- `packages/agent-modules/goal/src/store-port.ts`（grep 窗口 30–70、235–250）
- `packages/agent-modules/goal/src/budget-limit.ts`（全文 31 行）
- `packages/agent-modules/context-manager/src/manager.ts`（grep 窗口 220–300、460–520）
- `packages/agent-modules/context-manager/src/output-limit.ts`（grep 窗口 1–65）
- `packages/agent-modules/runaway-guard/src/state.ts`（grep 窗口 30–135）
- `packages/tui/src/application/run-coordinator.ts`（grep 窗口 260–285）

**grep 模式**
- `maxTurns|max_turns|maxIterations|maxSteps|max_iterations|MAX_TURNS|turnLimit`（全 `packages/`）
- `while \(|for await|do \{`（`packages/agent-core/src/pi-turn-runner/`）
- `compact`（`packages/agent-core/src/`、`packages/agent-runtime/src/`）
- `TurnTerminationReason`（`packages/agent-core/src/event-bridge/types.ts`）
- `acceptance|acceptanceCommand|exitCode|test_command|verifyCommand`（`packages/agent-core/`、`packages/agent-modules/`）
- `budget|tokenBudget|maxCost|costLimit`（`packages/agent-core/`）

**git**
- `git -C <vendor> rev-parse HEAD` → `3c21163c85a9684030cb147bfef48c6284fa3c46`（与名册一致）

**未做（只读约束）**：未安装依赖、未构建、未运行任何脚本或测试、未修改 vendor 仓任何文件；本仓只新增本文件。
