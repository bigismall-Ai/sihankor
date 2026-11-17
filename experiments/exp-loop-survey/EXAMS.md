# 循环模式调研批〇 · 四考题实录（防编造闸）

> 任务书：`/Users/moc/workspaces/SiAgent/experiments/exp-loop-survey-SPEC.md`「考题」段。
> 实跑日期：2026-11-17 ｜ 工具面：grep/read（外部仓只读，不执行）＋ 机械计数脚本（只读本仓产出件）。
> 纪律声明：外部仓**未 install／未 build／未运行任何代码**；本批全部结论出自 grep/read。

---

## 考题① 引文抽查（任抽 3 条代码引文 → vendor 仓 grep 命中才算数）

**实抽 5 条（超出下限 3 条，多抽 2 条以覆盖五家），全部命中，零编造。**

| # | 出处（报告件） | 引文（照抄） | grep 命中 | 结果 |
|---|---|---|---|---|
| 1 | `opencode.md` ③ 层 B | `const stepLimitReached = loaded.agent.info.steps !== undefined && step >= loaded.agent.info.steps` | `packages/core/src/session/runner/llm.ts:261`（逐字命中，含缩进） | ✅ 命中 |
| 2 | `raven.md` ① | `while iteration < iteration_cap:` | `raven/agent/loop/turn_path.py:1419` | ✅ 命中 |
| 3 | `zcode.md` ③ 层 C-6 / `ANCHORS.md` B6 | `export const TOTAL_TOKENS_BUDGET = 15_000_000;` | `apps/zcode-cli/packages/core/src/context/total-tokens.ts:2` | ✅ 命中 |
| 4 | `pi-agent.md` ② 面 B / ③ | `hasMoreToolCalls = !executedToolBatch.terminate` | `packages/agent/src/agent-loop.ts:281` | ✅ 命中 |
| 5 | `mcode.md` ③ 层 D / `ANCHORS.md` R3 | `The child can only return untrusted text` | `packages/agent-modules/goal/src/verification/subagent.ts:68` | ✅ 命中 |

**命中照抄（grep 原样输出）**
```
llm.ts:261:        const stepLimitReached = loaded.agent.info.steps !== undefined && step >= loaded.agent.info.steps
turn_path.py:1419:        while iteration < iteration_cap:
total-tokens.ts:2:export const TOTAL_TOKENS_BUDGET = 15_000_000;
agent-loop.ts:281:				hasMoreToolCalls = !executedToolBatch.terminate;
subagent.ts:68: * Readonly verifier child adapter. The child can only return untrusted text;
```

**判定：①通过（5/5 命中，零编造）。**

---

## 考题② 缺席如实（clone 失败/地址不可达 → 名册记缺席＋卡缺位说明，不许拿别家凑数）

- 名册：`/Users/moc/workspaces/SiAgent/research/vendor/README.md`「缺席小结」：**本批六家全部到场，零缺席**；两处传输事故（opencode 一次 SSL、pi-agent 一次 HEAD 破损）已如实记名，处置均为**原地重试**，未换地址、未拿别家凑数。
- 卡位：**六张卡全部在位**（`opencode.md` / `zcode.md` / `mcode.md` / `pi-agent.md` / `raven.md` / `deepseek-harness.md`），**无缺位说明需要写**。

**判定：②通过（零缺席，考题②未触发但已核对名册与卡位一一对应）。**

---

## 考题③ 基线闸抽查（每个「建议采纳」的模式必须带基线兼容性归位，缺归位＝该条退回）

**机械核对 `ANCHORS.md` 全部 26 个条目（A1–A6／R1–R11／B1–B9），逐条查「基线归位／建议采纳／为什么不学／若要学」四类归位标记：**

```
条目数=26 缺归位: 无 —— 26/26 条全带基线归位
```

**逐条归位清单（抽查表）**

| 条目 | 归位结论 | 采纳判定 |
|---|---|---|
| A1 轮数上限是标配 | 底子无关纯机制 | 采纳「有上限」事实＋zcode 的「上限命中后只准再跑一轮纯文本」（`turn-stop.ts:186`） |
| A2 失败不进下轮只留证 | 底子无关纯机制 | 采纳，并加「**持久化编辑**」这条他们都没有的（pi-agent `agent-session.ts:1336`） |
| A3 长程四件套齐全 | 底子无关纯机制 | **不采纳「长程＝功能清单」这个框架**（我们问法不同） |
| A4 状态住本体还是住对话 | ctx-first（部分，三家对三家） | 采纳 pi-agent/mcode/raven 三家做法，**不采纳「账＝会话消息树」形态** |
| A5 压实是共识 | 底子无关纯机制 | 采纳机制，**不采纳「摘要躺在对话史里」** |
| A6 打回判定权外移 | 底子无关纯机制 | 采纳「循环只执行、判定权在机构」，但**判定源换成验收命令** |
| R1 zcode 独立裁判（fail-open） | 形状纯机制／语义 chat-first／fail-open 与基线反向 | **采纳须改造**（改 fail-closed＋换判据） |
| R2 mcode 目标状态机＋乐观并发 | ctx-first（部分） | 纯机制可移植，AGT-21 最硬背书 |
| R3 mcode 裁判输出不可信 | 底子无关纯机制 | 纯机制可移植，建议直接采纳 |
| R4 raven 拒绝执行阶梯 | 底子无关纯机制 | 纯机制可移植，**判据源须换** |
| R5 raven 按回合 git 检查点 | 底子无关纯机制 | 纯机制可移植 |
| R6 raven 转录留档/占位 | ctx-first（部分） | 纯机制可移植，冷面最佳范本 |
| R7 opencode 子会话新上下文 | ctx-first（部分） | 纯机制可移植 |
| R8 zcode 残留显式收口 | ctx-first（部分） | 纯机制可移植 |
| R9 pi-agent 持久化上下文编辑 | ctx-first（部分） | 纯机制可移植，比 dsh/opencode 更贴我们 |
| R10 zcode 快速回填熔断 | 底子无关纯机制 | 纯机制可移植，喂 AGT-22「饱和」格 |
| R11 raven 回滚不消耗额度 | 底子无关纯机制 | 纯机制可移植 |
| B1 完成＝模型不再调工具 | chat-first | **不学**（可作降级面，不得作完成判据） |
| B2 触顶禁工具逼写总结 | chat-first | **不学**（禁工具可抄、逼总结不抄） |
| B3 裸 resume 接着聊 | chat-first | **不学** |
| B4 裁判 fail-open | 与基线反向 | **不学** |
| B5 摘要躺对话史 | chat-first | **不学**（摘要当指针，不当内容） |
| B6 提醒型资源治理 | chat-first | **不学**（提醒不是判据） |
| B7 缺省无界的上限/预算 | chat-first | **不学**（上限必须缺省存在） |
| B8 全量继承对话史 | chat-first | **不学**（这是基线本身） |
| B9 子代理额度从属父轮 | chat-first | **不学**（子任务自有账与验收命令） |

**判定：③通过（26/26 条带基线归位，零退回）。**

---

## 考题④ 证据密度（每卡六问每问至少一处 文件:行 级证据；「未找到」是合法答案但要写明找过哪里）

**机械核对六张卡 × 六问，逐节统计 `文件:行` 命中数：**

```
opencode: ①=7 | ②=7 | ③=24 | ④=6 | ⑤=8 | ⑥=7
zcode:    ①=7 | ②=5 | ③=25 | ④=6 | ⑤=9 | ⑥=8
mcode:    ①=8 | ②=5 | ③=17 | ④=6 | ⑤=9 | ⑥=3
pi-agent: ①=4 | ②=6 | ③=15 | ④=4 | ⑤=7 | ⑥=7
raven:    ①=8 | ②=9 | ③=20 | ④=4 | ⑤=7 | ⑥=6
deepseek-harness: ①=11 | ②=13 | ③=42 | ④=9 | ⑤=11 | ⑥=11
④ 判定: 全绿（6卡×6问均 ≥1 处 file:line）
```

**「未找到」的合法答案及其检索面写明（逐条点名）**

| 卡 | 问 | 未找到项 | 已写明的检索面 |
|---|---|---|---|
| opencode | ③ | 全局 token/金额/时间预算停机；「验收命令跑绿」式节点闸 | `packages/core/src/` grep `budget|maxTokens|tokenBudget|costLimit`；`runner/` grep `maxSteps|max_steps|maxTurns|maxIterations|verify|acceptance` |
| zcode | ③ | 「验收命令跑绿」式停机；硬性全局 token 停机 | `apps/zcode-cli/packages/core/src/` grep `acceptance|acceptanceCommand|exitCode|test_command|verifyCommand`；预算面查 `context/total-tokens.ts:2`＋`turn-loop.ts:438`（提醒式） |
| mcode | ③ | 「验收命令跑绿」式停机 | `packages/agent-core/`、`packages/agent-modules/` grep `acceptance|acceptanceCommand|exitCode|test_command|verifyCommand` |
| pi-agent | ③ | 「验收命令跑绿」式停机；全局 token/金额/时间预算 | `packages/agent/src/`、`coding-agent/src/core/` grep `verify|acceptance|acceptanceCommand|test_command|exitCode`；`budget|tokenBudget|maxCost|costLimit` |
| raven | ③ | 「验收命令跑绿」式停机；全局 token/金额预算停机 | `raven/agent/loop/`、`raven/agent/` grep `acceptance|acceptance_command|exit_code|test_command|verify_command`；`token_budget|max_tokens|cost_limit|budget` |
| deepseek-harness | ③ | 全局 token/金额/时间预算停机；「验收命令跑绿」式节点闸 | `packages/` grep `budget`；`max_turns|maxTurns|max_iterations|maxIterations|max_steps|maxSteps`（README 级反证 `packages/goal/goal-round-driver/README.md:128`） |

**判定：④通过（36 格全有 file:line 证据；6 处「未找到」均写明检索面）。**

---

## 附：产出物与纪律自检

| 项 | 状态 |
|---|---|
| 四件产出 | ✅ vendor 名册（`/Users/moc/workspaces/SiAgent/research/vendor/README.md`，不入 git）＋六张对表卡＋`COMPARISON.md`＋`ANCHORS.md`；另加本实录件 `EXAMS.md` |
| 外部仓只读 | ✅ 未 install／未 build／未执行任何 vendor 代码；只用 grep/read |
| 未 import/未拷码入仓 | ✅ 引文全部短摘录（≤5 行）带出处 |
| 数学册零触碰 | ✅ `core/mathematical-model/` 未动；`ANCHORS.md` 不写法条 |
| 本仓改动面 | ✅ 只新增 `experiments/exp-loop-survey/` 下文件；`core/law/gate-ledger.ndjson` 按指令**未动、未 stage** |
| 门禁（gates） | ⚠️ **本轮未跑全套门禁**（本单零码改，产出全在 `experiments/exp-loop-survey/` 下，不触法源/执法面）；且按指令不动 `core/law/gate-ledger.ndjson`，避免 collect 台账行被本单碰。**此为如实偏差，补跑责任归主编排。** |
| AGENTS/HANDBOOK 重渲 | ⚠️ 未跑（本单无模板叙述改动，叙述面与版面不变；「补笔」项待主编排在最终提交后统一跑） |
