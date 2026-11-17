# pi-agent（badlogic/pi-mono）· 六问对表卡

- 仓：https://github.com/badlogic/pi-mono ｜ license：MIT（仓 LICENSE 首行「MIT License / Copyright (c) 2025 Mario Zechner」）｜ clone hash：`1f6f319bb28992a40b99c147fffb23b65a23129d` ｜ clone 日期：2026-11-17
- 研读重点：`packages/agent`（核心环）与 `packages/coding-agent`（宿主层）；另看 `packages/durable`（另一套 harness 层）。
- 取件级别：**源码抽样**（`packages/agent/src/agent-loop.ts`（全文 952 行）精读；`packages/coding-agent/src/core/agent-session.ts`、`session-manager.ts`、`compaction/` 按 grep 窗口精读；`packages/durable` 按 README＋源码抽样）。
  - ①源码抽样（精读）｜②源码抽样｜③源码抽样（精读）｜④源码抽样（精读）｜⑤源码抽样｜⑥源码抽样（精读）

---

## ① 主循环骨架

**两层嵌套循环（外层＝follow-up 续跑、内层＝工具轮），无独立评估环。**

核心环在 `packages/agent/src/agent-loop.ts`：

- 证据：`packages/agent/src/agent-loop.ts:188`（外层）
  ```typescript
  // Outer loop: continues when queued follow-up messages arrive after agent would stop
  while (true) {
  ```
- 证据：`packages/agent/src/agent-loop.ts:192`（内层）
  ```typescript
  // Inner loop: process tool calls and steering messages
  while (hasMoreToolCalls || pendingMessages.length > 0) {
  ```
- 驱动函数：`runLoop` — `packages/agent/src/agent-loop.ts:172`；对外入口 `agentLoop`（`:47`）与「续跑/重试用」入口 `agentLoopContinue`（`:80`，注释明写「Used for retries - context already has user message or tool results.」）。
- 每轮的「装配」接缝有三条：`prepareNextTurn`（`:195`，轮间重装配）、`prepareRequest`（`:228`，请求前改上下文/模型）、`finishTurn`（`:295`，轮末裁决）。

**评估环不在核心环里**：`finishTurn` 是宿主给的回调，核心环只问它「结束还是继续」；裁决权在宿主（`packages/coding-agent/src/core/agent-session.ts:951`–`:961`）。

- 基线归位：**底子无关纯机制**（两层嵌套是纯骨架）
- 基线兼容性：**纯机制可移植** —— 但「轮」的续跑完全靠**往同一个会话里追加消息**（`pendingMessages`/`followUpMessages`），下一轮天然继承上一轮消息，chat-first 味浓。

---

## ② 打回/重试

**三条面，判定权全在宿主，核心环只执行。**

**面 A：请求失败 → 宿主决定要不要再来一次**

- 证据：`packages/coding-agent/src/core/agent-session.ts:1269`
  ```typescript
  private _willRetryAfterAgentEnd(event: Extract<AgentEvent, { type: "agent_end" }>): boolean {
    if (this._agentRunAbortRequested) return false;
    const settings = this.settingsManager.getRetrySettings();
    if (!settings.enabled || this._retryAttempt >= settings.maxRetries) {
      return false;
    }
  ```
- 上限＝宿主设置 `maxRetries`（`packages/coding-agent/src/core/agent-session.ts:1272`）；退避来自 `@earendil-works/pi-ai` 的 `retryDelayMs`（`packages/coding-agent/src/core/agent-session.ts:35` 的 import）。

**面 B：工具批次自带「终止」位**（宿主工具可以叫停整轮）

- 证据：`packages/agent/src/agent-loop.ts:281`
  ```typescript
  hasMoreToolCalls = !executedToolBatch.terminate
  ```
  `terminate` 由 `shouldTerminateToolBatch(finalizedCalls)` 决定（`packages/agent/src/agent-loop.ts:588`）——即工具执行面可以让整轮工具轮不再继续。

**面 C：失败那次被「持久化地从模型上下文里抹掉」**（本仓最独特的一条）

- 证据：`packages/coding-agent/src/core/agent-session.ts:1313`
  ```typescript
  private _omitRecoveryAttempt(message: AssistantMessage): void {
  ```
  注释（`:1308`–`:1311`）：「Persistently omit a failed attempt and its tool results from model context. Results are found in the projected context, so the pair stays together whether the attempt comes from the current run or a resumed session.」
- 实现走 `sessionManager.appendContextEdit(targetId, null)`（`:1336`）——**在会话树里记一条「删除这条上下文」的编辑**，再 `_refreshFinalizedContext()`（`:1340`）重投影。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植，且面 C 值得当范本** —— 「失败证据留在账里、不喂回模型」在 pi-agent 是**持久化编辑**（会话树上一条可重放的删除记录），不是临时丢弃；这与 ctx-first 的「失败证据留档、对话面不自愈」几乎同构，差别只在账本形态（会话树 vs 独立账本）。

---

## ③ 停机判据（主菜）

**核心环（`packages/agent`）没有轮数上限**——检索 `packages/agent/`、`packages/coding-agent/src/core/` 全域 grep `maxTurns|maxIterations|maxSteps|max_iterations|max_turns`：**核心环零命中**；`maxTurns` 只出现在另一套 harness（`packages/durable`）。

核心环的停机理由有四类：

| # | 理由 | 触发 | 位置 |
|---|---|---|---|
| 1 | **流报错/中止** → 立刻收口 | `message.stopReason === "error" \|\| "aborted"` | `packages/agent/src/agent-loop.ts:254` |
| 2 | **工具批次 terminate** → 内层退出 | `executedToolBatch.terminate` | `packages/agent/src/agent-loop.ts:281`、`:588` |
| 3 | **宿主裁决 end** → 整轮结束 | `decision?.action === "end"` | `packages/agent/src/agent-loop.ts:298` |
| 4 | **无工具调用且无待处理消息** → break | 内层条件落空 | `packages/agent/src/agent-loop.ts:192`、`:326` |

另有三条「续跑而非停机」的面：

- 5. **follow-up 消息** → 外层续跑 — `packages/agent/src/agent-loop.ts:311`–`:317`
- 6. **steering 消息**（用户在等的时候插话）→ 内层继续 — `packages/agent/src/agent-loop.ts:185`、`:304`
- 7. **宿主显式 continue**（`decision.action === "continue"`）→ 补一个纯上下文轮 — `packages/agent/src/agent-loop.ts:303`、`:320`–`:323`

**宿主层（coding-agent）追加的判据**：

- 8. **输出 token 截断** → 该消息里的所有工具调用一律判失败、让模型重发（不是停机，是打回）— `packages/agent/src/agent-loop.ts:276`–`:279`、`:488`–`:513`（`failToolCallsFromTruncatedMessage`）
- 9. **重试上限** → 不再重试 — `packages/coding-agent/src/core/agent-session.ts:1272`
- 10. **上下文超阈** → 压实后继续 — `packages/coding-agent/src/core/compaction/compaction.ts:269`（`contextTokens > contextWindow - settings.reserveTokens`）
- 11. **压缩后仍放不下** → 走 overflow 恢复路径 — `packages/coding-agent/src/core/agent-session.ts:970`（`_compactBeforeNextAssistantResponse`）

**`packages/durable`（另一套 harness）的唯一轮数上限**（不是核心环的）：

- 12. **`maxTurns` 触顶 → 该轮跑完工具后以 `turn_limit` 失败收口** — `packages/durable/src/harness/generation.ts:1297`
  ```typescript
  } else if (maxTurns !== undefined && turns >= maxTurns) {
  ```
  计数器定义 `packages/durable/src/harness/live.ts:145`（「Tool rounds so far, which `AgentState.maxTurns` bounds; an `onYield` continuation starts the count over.」）。

### 未找到（检索面写明）

- **「验收命令跑绿」式节点闸停机**：未找到。检索 `packages/agent/src/` 与 `packages/coding-agent/src/core/` grep `verify|acceptance|acceptanceCommand|test_command|exitCode|acceptance_test`（命中只有 tool 定义与 UI 文本，无「跑一条命令判过」的停机面）。
- **全局 token/金额/时间预算**：未找到。检索 `packages/agent/src/`、`packages/coding-agent/src/core/` grep `budget|tokenBudget|maxCost|costLimit`（命中只有 compaction 的 `reserveTokens`/`keepRecentTokens` 与 usage 统计）。

- 基线归位：**chat-first**
- 基线兼容性：**包袱（依赖对话连续性，学了反漂解）** —— 「完成」的来源是「模型不再调工具」（`packages/agent/src/agent-loop.ts:192` 的 `hasMoreToolCalls` 落空）或「宿主说 end」（`:298`）；**核心环连一个轮数上限都没有**（唯一上限在另一套 durable harness 的 `packages/durable/src/harness/generation.ts:1297`），照搬进 ctx-first ＝ 把「唯一 done 定义＝验收命令跑绿」换成「模型说 done」，且连兜底轮数闸都没有。

---

## ④ 失败信息进下轮

**分三种，一半是「丢弃」，但丢弃是持久化的。**

1. **工具失败 → 以错误结果进下轮（可见）**：证据 `packages/agent/src/agent-loop.ts:502`
   ```typescript
   result: createErrorToolResult(
     `Tool call "${toolCall.name}" was not executed: the response hit the output token limit, so its arguments may be truncated. Re-issue the tool call with complete arguments.`,
   ),
   ```
2. **流被截断 → 该消息里全部工具调用判失败并显式要求重发**：证据 `packages/agent/src/agent-loop.ts:488`–`:513`（`failToolCallsFromTruncatedMessage`，注释：「None of them are safe to execute; report each as an error so the model can re-issue them.」）
3. **恢复性失败（网络/流失败）→ 失败那次＋其工具结果被持久化抹出模型上下文**：证据 `packages/coding-agent/src/core/agent-session.ts:1308`–`:1341`（见 ② 面 C）。**注意：抹的是「模型上下文」，账本（会话树）里那条失败记录仍在**——它是被「上下文编辑」标记掉的，不是被删掉。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— 且第 3 条是六家里最像 ctx-first 的一条：**失败证据留档、对话面不自愈**（`packages/coding-agent/src/core/agent-session.ts:1336` 记编辑而非删记录）。

---

## ⑤ 长程支撑

**四项全在，状态落在会话树而不是对话记忆。**

1. **Checkpoint（语义耐久点）** — 会话条目落盘；`SessionManager` 每条 entry 有 id＋parentId 构成树（`packages/coding-agent/src/core/session-manager.ts:987`–`:989`：「Each session entry has an id and parentId forming a tree structure. The "leaf" pointer tracks the current position.」）。
2. **Resume** — `packages/coding-agent/src/core/session-manager.ts:1032`（「Switch to a different session file (used for resume and branching)」）；恢复后按 leaf 路径重投影（`packages/coding-agent/src/core/session-manager.ts:544`–`:551` `buildSessionProjection`）。
3. **Subtask decomposition** — 分支会话（branching）＋子代理；分支摘要单独成面（`packages/coding-agent/src/core/compaction/branch-summarization.ts`，预留 token `reserveTokens = 16384`，`:89`–`:90`、`:320`）。
4. **Context compaction** — `packages/coding-agent/src/core/compaction/compaction.ts:122`–`:129`（`reserveTokens: 16384`、`keepRecentTokens: 20000`）、`:269`（触发阈值）；压缩摘要＋保留尾部原文入历史（`packages/coding-agent/src/core/compaction/compaction.ts:431`–`:472`）。

**「状态住在哪」的准确表述**：状态住在**会话条目的树**里，模型上下文是该树沿 leaf 路径的**投影**（`packages/coding-agent/src/core/session-manager.ts:549`：`const path = buildSessionPath(entries, leafId, byId)`）。

- 基线归位：**ctx-first（部分）**
- 基线兼容性：**纯机制可移植** —— 值得抄的是「**状态在账（条目树）、上下文是账的投影**」这一层（`packages/coding-agent/src/core/session-manager.ts:544`–`:551`）；差别在于账本是会话条目（与对话消息同构），不是独立的证据集。

---

## ⑥ 上下文装配

**消息体＝全量继承（chat-first）；重装配只发生在「轮间接缝」，且由宿主提供。**

- 证据：消息是**累积 push** 的 — `packages/agent/src/agent-loop.ts:223`（`currentContext.messages.push(message)`）、`:284`–`:286`（工具结果 push 进上下文）。
- 证据：**每轮可重装配** — `packages/agent/src/agent-loop.ts:195`（`config.prepareNextTurn?.(lastCompletedTurn)`，返回 `{context, messages, model, thinkingLevel}`，宿主可整段换掉上下文）；宿主实现在 `packages/coding-agent/src/core/agent-session.ts:969`–`:996`（`prepareNextTurnWithContext`，其中 `:970` 先做压实）。
- 证据：**请求前还有一个变换钩子** — `packages/agent/src/agent-loop.ts:399`
  ```typescript
  if (config.transformContext) {
    messages = await config.transformContext(messages, signal)
  }
  ```
  （`AgentMessage[] → AgentMessage[]`，宿主可任意裁剪。）
- 冷面：压实摘要＋保留尾部原文（`packages/coding-agent/src/core/compaction/compaction.ts:431`–`:472`）；分支摘要（`packages/coding-agent/src/core/compaction/branch-summarization.ts:89`）。

- 基线归位：**chat-first**
- 基线兼容性：**包袱（依赖对话连续性，学了反漂解）** —— 核心环的默认形态是「消息全量累积 push」（`packages/agent/src/agent-loop.ts:223`、`:284`），重装配能力在**宿主**手里（`:195`、`:399`），核心环自己不挑拣。照搬＝轮与轮之间唯一状态载体是对话历史。

---

## 基线兼容性总表

| 问 | 归位 | 兼容性 | 理由 |
|---|---|---|---|
| ① 主循环骨架 | 底子无关纯机制 | 纯机制可移植 | 外层 follow-up／内层工具轮两层嵌套（`packages/agent/src/agent-loop.ts:188`、`:192`）是纯骨架；续跑靠追加消息，带 chat-first 味。 |
| ② 打回/重试 | 底子无关纯机制 | 纯机制可移植 | 判定权在宿主（`packages/coding-agent/src/core/agent-session.ts:1272`、`:951`–`:961`）；工具批次可 terminate（`packages/agent/src/agent-loop.ts:281`）；失败那次以**持久化上下文编辑**抹出模型上下文（`packages/coding-agent/src/core/agent-session.ts:1336`）——面 C 值得当范本。 |
| ③ 停机判据 | chat-first | 包袱（依赖对话连续性，学了反漂解） | 四类理由全在 `packages/agent/src/agent-loop.ts:254`/`:281`/`:298`/`:326`；核心环**无轮数上限**（唯一上限在 `packages/durable/src/harness/generation.ts:1297`）；无验收命令闸、无 token 预算（检索面见 ③ 末）。 |
| ④ 失败信息进下轮 | 底子无关纯机制 | 纯机制可移植 | 工具失败以 error 结果进下轮（`packages/agent/src/agent-loop.ts:502`）；截断消息全部工具判失败要求重发（`:488`–`:513`）；恢复性失败持久化抹出但留证（`packages/coding-agent/src/core/agent-session.ts:1308`–`:1341`）。 |
| ⑤ 长程支撑 | ctx-first（部分） | 纯机制可移植 | 条目树＋leaf 指针＋投影（`packages/coding-agent/src/core/session-manager.ts:987`–`:989`、`:544`–`:551`）、resume（`:1032`）、分支摘要（`packages/coding-agent/src/core/compaction/branch-summarization.ts:89`）、压实（`packages/coding-agent/src/core/compaction/compaction.ts:122`–`:129`）。 |
| ⑥ 上下文装配 | chat-first | 包袱（依赖对话连续性，学了反漂解） | 消息全量累积 push（`packages/agent/src/agent-loop.ts:223`、`:284`–`:286`），重装配由宿主钩子提供（`:195`、`:399`），核心环不挑拣。 |

---

## 本仓检索足迹（证明找过哪里）

**目录/包级**
- `ls packages/`（agent／ai／chord／codemode／coding-agent／durable／env／evals／mcp／schema／telemetry／tui）、`ls packages/coding-agent/src/core/`（40 个文件）、`ls packages/coding-agent/src/core/compaction/`、`ls packages/agent/src/`

**逐文件精读（源码）**
- `packages/agent/src/agent-loop.ts`（全文 952 行）
- `packages/coding-agent/src/core/agent-session.ts`（grep 窗口 930–1010、1258–1365、2195–2200、2890–2920）
- `packages/coding-agent/src/core/session-manager.ts`（grep 窗口 380–600、985–1090）
- `packages/coding-agent/src/core/compaction/compaction.ts`（grep 窗口 110–135、260–275、425–480）
- `packages/coding-agent/src/core/compaction/branch-summarization.ts`（grep 窗口 85–95、295–330）
- `packages/durable/src/harness/generation.ts`（grep 窗口 1270–1305）、`packages/durable/src/harness/live.ts`（grep 窗口 140–150）

**README 级交叉佐证**
- `packages/durable/README.md`（`:495` maxTurns 配置、`:505` 轮数上限语义、`:664` 失败理由表、`:741` 每会话压缩设置）

**grep 模式**
- `maxTurns|maxIterations|maxSteps|max_iterations|max_turns`（全 `packages/`）
- `while \(|for await|do \{`（`packages/agent/src/`）
- `finishTurn|action: "end"|action: "continue"|prepareNextTurn`（`packages/coding-agent/src/core/agent-session.ts`）
- `compact`（`packages/coding-agent/src/core/`）
- `threshold|keepRecent|reserveTokens|percent`（`packages/coding-agent/src/core/compaction/`）
- `max_turns|maxTurns|turnLimit|iterationLimit`（全 `packages/`）
- `verify|acceptance|acceptanceCommand|test_command|exitCode`（`packages/agent/src/`、`packages/coding-agent/src/core/`）
- `budget|tokenBudget|maxCost|costLimit`（`packages/agent/src/`、`packages/coding-agent/src/core/`）
- `retry|Retry`（`packages/coding-agent/src/core/agent-session.ts`）

**git**
- `git -C <vendor> rev-parse HEAD` → `1f6f319bb28992a40b99c147fffb23b65a23129d`（与名册一致）

**未做（只读约束）**：未安装依赖、未构建、未运行任何脚本或测试、未修改 vendor 仓任何文件；本仓只新增本文件。
