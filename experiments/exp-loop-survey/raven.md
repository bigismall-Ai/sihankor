# raven（EverMind-AI/Raven）· 六问对表卡

- 仓：https://github.com/EverMind-AI/Raven ｜ license：Apache-2.0（仓 LICENSE 首行「Apache License / Version 2.0, January 2004」）｜ clone hash：`dc35a0507b90c743fd4eaa0a12a2363b560cee77` ｜ clone 日期：2026-11-17
- 取件级别：**源码抽样**（`raven/agent/loop/` 全 16 文件按需精读；`raven/agent/context/`、`raven/agent/window/`、`raven/agent/subagent/backends/` 抽样；`raven/config/` 与 `raven/core/engine_stack.py` grep 窗口）。
  - ①源码抽样（精读）｜②源码抽样（精读）｜③源码抽样（精读）｜④源码抽样｜⑤源码抽样｜⑥源码抽样（精读）

---

## ① 主循环骨架

**两层：主 ReAct 迭代环（一层 while）＋ 回合外壳（AgentLoop.run_turn）。没有独立的「评估环」文件。**

- 证据：`raven/agent/loop/turn_path.py:1419`
  ```python
  while iteration < iteration_cap:
  ```
  环体＝「取注入消息 → 调模型 → 跑工具 → 收口/续跑」，环入口由 `run_turn` 驱动（`raven/agent/spine_runner.py:26`：`return await self._loop.run_turn(req, emit, drain, stream=self._stream)`）。
- **每轮开头先查预算、再计数**：证据 `raven/agent/loop/turn_path.py:1425`
  ```python
  if budgets.wall_clock_seconds is not None and (monotonic() - turn_t0) >= budgets.wall_clock_seconds:
      stopped_by = "wall_clock"
  ```
  随后 `iteration += 1`（`:1433`），并逐轮打日志 `Iteration {}/{} model={}`（`:1434`–`:1439`）。
- **轮次上限从策略层取**：`raven/agent/loop/turn_path.py:1235`
  ```python
  iteration_cap = policy.max_iterations or self.max_iterations
  ```
  默认值 40：`raven/agent/loop/bundles.py:77`（`max_iterations: int = 40`）；会话级覆盖：`raven/agent/loop/_shared.py:542`（`max_iterations: int | None = None` → 继承）与 `raven/agent/loop/wiring.py:613`–`:626`（属性解析 `configured or self._default_max_iterations`）。
- **子代理另有一套环**，上限更小：`raven/agent/subagent/backends/raven_loop.py:222`（`_MAX_ITERATIONS = 15`）。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— 「显式轮数上限＋墙钟预算」是纯骨架；但 raven 的「轮」是**一个会话里的迭代**，下一轮仍是同一串消息（见 ⑥）。

---

## ② 打回/重试

**raven 是六家里唯一有「拒绝执行工具调用」的一档：打回分三级阶梯（nudge → refuse → 停轮）。**

**面 A：工具失败连击 → 换路子提醒（nudge）**

- 证据：`raven/agent/loop/failure_streak.py:3`（「The agent loop injects a change-approach nudge after the same tool fails the …」）、`:52`（`failure_class`：按错误文本粗分类，避免把不同成因算成一条streak）、`:63`–`:64`。
- 注入点：`raven/agent/loop/turn_path.py:98`（注释「Tool-failure-loop break: nudge after the same tool fails deterministically …」）。

**面 B：无进展守卫（NoProgressGuard）——从「提醒」升级到「拒绝执行」再到「停轮」**

- 证据：`raven/agent/loop/no_progress.py:22`–`:23`（「The nudge alone was not enough. It is advisory text, it can only fire once for … **the ladder (:class:`NoProgressGuard`): nudge, then refuse the call without running it, then** …」）
- 动作枚举：`raven/agent/loop/no_progress.py:163`（`END_TURN = auto()` ——「the refusals were ignored too; stop the turn」）、`:191`（`refusals: int = 0`）、`:196`–`:201`（机会账 `spend.used`）、`:204`（`class NoProgressGuard`）、`:244`（构造参数 `nudge_at` / `refuse_at` / `max_nudges` / `max_refusals`）、`:258`（`def check(self, tool, arguments) -> tuple[NoProgressAction, str]`）、`:280`（`if spend.used >= self._max_refusals:`）。
- 阈值（类常量）：`raven/agent/loop/main.py:109`（`_NO_PROGRESS_THRESHOLD = 8`）、`:116`（`_NO_PROGRESS_MAX = 2`）、`:124`（`_NO_PROGRESS_REFUSE = 12`）、`:132`（`_NO_PROGRESS_REFUSALS_MAX = 3`）；装配点 `raven/agent/loop/turn_path.py:1167`–`:1170`。
- 拒绝话术（明确告知还剩几次）：`raven/agent/loop/no_progress.py:113`–`:116`（「Sending this same call again will be refused {refusals_left} more time(s), and then this turn ends.」）。

**面 C：钩子回滚（hook rollback）——回滚本轮消息重采样，且不消耗迭代额度**

- 证据：`raven/agent/loop/turn_path.py:1328`–`:1332`（「Honor a hook's rollback: pop everything this iteration appended and re-sample **without consuming an iteration**.」）、`:1362`（`iteration -= 1`）。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— raven 的「拒绝执行工具调用」是六家里最接近「闸未过就拦下」的动作（`raven/agent/loop/no_progress.py:258`），但**闸的判据是调用指纹的重复度**（同一调用反复出现且输出无变化），不是「验收命令跑绿」。照搬须换判据源：指纹重复 → 换成「验收命令未过」。

---

## ③ 停机判据（主菜）

**分五层：**

### 层 A — 轮数与时钟

- 1. **迭代上限耗尽**（默认 40，可按会话/模式覆盖） — `raven/agent/loop/turn_path.py:1419`（`while iteration < iteration_cap`）、`raven/agent/loop/bundles.py:77`、覆盖链 `raven/agent/loop/_shared.py:542` → `raven/agent/loop/wiring.py:613`–`:626`。
- 2. **墙钟预算耗尽** → `stopped_by = "wall_clock"` — `raven/agent/loop/turn_path.py:1425`–`:1432`；预算由 hook 写进 `TURN_BUDGETS_KEY`（`raven/agent/loop/turn_path.py:1248`），**缺省无界**（`:1246`–`:1247`：「defaulting to unbounded」）。

### 层 B — 无进展／失败连击（工具层）

- 3. **拒绝次数用尽 → 停轮** — `raven/agent/loop/no_progress.py:280`、`raven/agent/loop/no_progress.py:163`（`END_TURN`）。
- 4. **停轮话术** — `raven/agent/loop/no_progress.py:131`（`no_progress_stop(tool, refusals, rescues)`）、`:135`（说明「refused N times」）。

### 层 C — 恢复面

- 5. **空回复恢复（empty recovery）** — 策略位 `raven/agent/loop/bundles.py:78`（`empty_recovery`）、`raven/agent/loop/recovery.py:212`（`post_tool_empty_max_nudges`）；静默判定 `raven/agent/context/silence.py`。
- 6. **死路检测（dead end）** — `raven/agent/loop/dead_end.py`（模块级）。

### 层 D — 人工与生命周期

- 7. **ask_user 人工应答**（轮内可问，轮末问不动就停） — `raven/agent/loop/turn_path.py:1391`（「The continuation failed, or the turn has no iteration or time left to ask for it.」）。
- 8. **子代理轮数上限 15** — `raven/agent/subagent/backends/raven_loop.py:222`。
- 9. **子代理并发/时频上限** — `raven/agent/loop/bundles.py:46`–`:47`（`max_concurrent_subagents: int = 8`、`max_subagent_spawns_per_hour: int = 30`）。

### 层 E — 兜底话术面

- 10. **迭代上限耗尽时的收口合成** — `raven/agent/loop/turn_path.py:879`（`text = fallback or _MAX_ITER_STATIC_FALLBACK.format(n=self.max_iterations)`）、`:918`（流式路径同款兜底）；模板常量 `raven/agent/loop/_shared.py:17` 导入处（`_MAX_ITER_STATIC_FALLBACK`、`_MAX_ITER_SYNTHESIS_PROMPT`，`raven/agent/loop/turn_path.py:17`–`:18`）。

### 未找到（检索面写明）

- **「验收命令跑绿」式停机**：未找到。检索 `raven/agent/loop/`、`raven/agent/` 全域 grep `acceptance|acceptance_command|exit_code|test_command|verify_command`（命中只有 goal/planbook/playbook 的业务面，无「跑一条命令判过」的停机判据）。
- **全局 token / 金额预算停机**：未找到。检索 `raven/agent/` grep `token_budget|max_tokens|cost_limit|budget`（命中是墙钟预算 `wall_clock_seconds` 与 playbook 预算，无 token 金额停机）。

- 基线归位：**chat-first**
- 基线兼容性：**部分可移植** —— 值得抄：**显式轮数上限**（`raven/agent/loop/bundles.py:77`）、**墙钟预算**（`raven/agent/loop/turn_path.py:1425`）、**拒绝次数用尽即停轮**（`raven/agent/loop/no_progress.py:280`）——这三条都是纯机制，进了 ctx-first 也不带对话包袱。**不抄的**：raven 的停机仍以「模型不再调工具/工具层判死」为准，**没有验收命令闸**（检索面见上）。

---

## ④ 失败信息进下轮

**工具结果（含错误）原样进历史；另有「窗口瘦身」把老载荷换成占位。**

- 证据：`raven/agent/context/builder.py:192`（`add_tool_result`）、`:236`
  ```python
  messages.append({"role": "tool", "tool_call_id": tool_call_id, "name": tool_name, "content": content})
  ```
- 证据：**窗口瘦身** — `raven/agent/window/shrink.py:89`（`emergency_shrink(messages) -> tuple[list[dict], int]`）、`:94`（「messages with a short placeholder frees the most tokens while keeping …」）、`:145`（`demote_tool_images`）、`:205`（`window_images(..., keep: int)`，`:220`「`keep` loses its pictures」）。
- 证据：**老载荷留档但只留指针** — `raven/agent/window/shrink.py:78`（「record keeps the body itself (see ``turn_log``) and this text only ever lives …」）、`raven/agent/window/turn_log.py`（转录留存面）。

- 基线归位：**底子无关纯机制**
- 基线兼容性：**纯机制可移植** —— 且 raven 的「**老载荷留档、模型面只留占位**」（`raven/agent/window/shrink.py:78`＋`:89`）**正是 ctx-first 冷面指针的形状**（账本留全文、上下文留指路），是六家里最接近我们「冷面只增不减」的一条。

---

## ⑤ 长程支撑

1. **Checkpoint（语义耐久点）** — `raven/agent/loop/checkpoint.py:229`（`class CheckpointService`）、`:232`（影子 git 仓 `.raven/shadow.git`）、`:423`（`commit_turn(label)`）——**按回合做 git 提交**，可回看可回滚。
2. **Resume** — 会话重开按记录重放（`raven/agent/loop/main.py` 的 `run_turn` 路径；`raven/agent/loop/first_call.py:44`（`FirstCallGuard`：给「请求发出之前」的各阶段 await 设时限））。
3. **Subtask decomposition** — 子代理（`raven/agent/subagent/`，含 DAG：`raven/agent/subagent/dag_runner.py`、`dag_verdict.py`、`dag_handover.py`）＋任务板（`raven/agent/task_board/`）；子代理默认环上限 15（`raven/agent/subagent/backends/raven_loop.py:222`）。
4. **Context compaction** — `raven/agent/window/compaction.py`；窗口瘦身 `raven/agent/window/shrink.py:89`；图片降级 `raven/agent/window/shrink.py:145`。
5. **另有**：记忆（`raven/agent/subagent_memory.py`、`raven/agent/knowledge_scope.py`）、hook 体系（`raven/agent/hook/`）、playbook（`raven/playbook/`）。

- 基线归位：**ctx-first（部分）**
- 基线兼容性：**纯机制可移植** —— 值得抄的两条：①**按回合做 git 检查点**（`raven/agent/loop/checkpoint.py:423`）；②**转录留档、上下文只留占位**（`raven/agent/window/shrink.py:78`、`:89`）。

---

## ⑥ 上下文装配

**消息体＝全量历史投影（chat-first）；冷面＝压实摘要＋窗口占位＋转录指针。**

- 证据：`raven/agent/context/builder.py:142`（`build_messages(history, ...)`），`:167`（`*history,` ——历史整体摊进消息体），`:156`（同角色相邻消息会被规整）。
- 证据：system prompt 每次现拼 — `raven/agent/context/builder.py:55`（`build_system_prompt(current_message)`）、`:118`（`_build_runtime_context`）、`:127`（`_load_bootstrap_files`）。
- 证据：工具结果追加面 — `raven/agent/context/builder.py:192`（`add_tool_result`）、`:239`（`add_assistant_message`）。
- 冷面：窗口占位＋转录留档（`raven/agent/window/shrink.py:78`、`:89`）、压实（`raven/agent/window/compaction.py`）。

- 基线归位：**chat-first**
- 基线兼容性：**包袱（依赖对话连续性，学了反漂解）** —— 每轮上下文＝历史整体（`raven/agent/context/builder.py:167`）；ctx-first 的「每轮重装配＝热面证据＋冷面指针」只在**载荷层**成立（`raven/agent/window/shrink.py:89`），在**消息层**不成立。

---

## 基线兼容性总表

| 问 | 归位 | 兼容性 | 理由 |
|---|---|---|---|
| ① 主循环骨架 | 底子无关纯机制 | 纯机制可移植 | 单层 `while iteration < iteration_cap`（`raven/agent/loop/turn_path.py:1419`）＋上限 40（`raven/agent/loop/bundles.py:77`）；子代理另 15（`raven/agent/subagent/backends/raven_loop.py:222`）。 |
| ② 打回/重试 | 底子无关纯机制 | 纯机制可移植 | 三级阶梯 nudge→refuse→停轮（`raven/agent/loop/no_progress.py:22`–`:23`、`:258`、`:280`）；钩子回滚不消耗额度（`raven/agent/loop/turn_path.py:1328`–`:1362`）。**闸的判据须换源**（重复指纹 → 验收命令）。 |
| ③ 停机判据 | chat-first | 部分可移植（判据可抄、闸不可抄） | 轮数上限（`raven/agent/loop/bundles.py:77`）、墙钟预算（`raven/agent/loop/turn_path.py:1425`）、拒绝用尽停轮（`raven/agent/loop/no_progress.py:280`）、兜底话术（`raven/agent/loop/turn_path.py:879`）；无验收命令闸、无 token 预算（检索面见 ③ 末）。 |
| ④ 失败信息进下轮 | 底子无关纯机制 | 纯机制可移植 | 工具结果/错误进历史（`raven/agent/context/builder.py:236`）；老载荷留档、上下文留占位（`raven/agent/window/shrink.py:78`、`:89`）——最接近 ctx-first 冷面指针的一条。 |
| ⑤ 长程支撑 | ctx-first（部分） | 纯机制可移植 | 按回合 git 检查点（`raven/agent/loop/checkpoint.py:229`、`:423`）、子代理 DAG（`raven/agent/subagent/dag_runner.py`）、压实与瘦身（`raven/agent/window/compaction.py`、`raven/agent/window/shrink.py:89`）。 |
| ⑥ 上下文装配 | chat-first | 包袱（依赖对话连续性，学了反漂解） | 每轮摊入全部历史（`raven/agent/context/builder.py:167`），冷面只落在载荷层（`raven/agent/window/shrink.py:89`）。 |

---

## 本仓检索足迹（证明找过哪里）

**目录/包级**
- `ls`（仓根）、`ls raven/agent/`、`ls raven/agent/loop/`（16 文件）、`ls raven/agent/context/`、`ls raven/agent/window/`、`ls raven/agent/subagent/`

**逐文件精读（源码）**
- `raven/agent/loop/turn_path.py`（grep 窗口 870–930、1220–1300、1310–1440）
- `raven/agent/loop/bundles.py`（全文 122 行）
- `raven/agent/loop/main.py`（grep 窗口 90–140、210–270）
- `raven/agent/loop/no_progress.py`（grep 窗口 1–50、60–120、125–210、240–290）
- `raven/agent/loop/failure_streak.py`（grep 窗口 1–90）
- `raven/agent/loop/checkpoint.py`（grep 窗口 170–240、420–430）
- `raven/agent/loop/wiring.py`（grep 窗口 605–660）、`raven/agent/loop/_shared.py`（grep 窗口 530–545）
- `raven/agent/context/builder.py`（grep 窗口 45–175、190–250）
- `raven/agent/window/shrink.py`（grep 窗口 70–100、140–170、200–270）
- `raven/agent/subagent/backends/raven_loop.py`（grep 窗口 205–240）
- `raven/spine_runner.py`（全文 36 行）

**grep 模式**
- `max_iterations`（全 `raven/`）
- `while True`（`raven/agent/`）
- `iteration`（`raven/agent/loop/turn_path.py`）
- `class NoProgressGuard|DEFAULT|refusals|nudge_after|threshold|def check`（`raven/agent/loop/no_progress.py`）
- `class |def |threshold|nudge|streak`（`raven/agent/loop/failure_streak.py`、`checkpoint.py`）
- `acceptance|acceptance_command|exit_code|test_command|verify_command`（`raven/agent/`）
- `token_budget|max_tokens|cost_limit|budget`（`raven/agent/`）
- `maxTurns`（`apps/` 不适用；`raven/` 内为 `max_iterations`）

**git**
- `git -C <vendor> rev-parse HEAD` → `dc35a0507b90c743fd4eaa0a12a2363b560cee77`（与名册一致）

**未做（只读约束）**：未安装依赖、未构建、未运行任何脚本或测试、未修改 vendor 仓任何文件；本仓只新增本文件。
