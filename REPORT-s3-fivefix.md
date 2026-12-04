# S3 五条假公式修复报告

- 工作树：`sihankor-wt-s3-fivefix`
- 分支：`law/fix-five-false`
- 租约：`ls-85bf70acf68d04d0`
- 基底：`55ce17ef`（开工时 master 头）
- 日期：2026-12-04

## 〇、结论先行

1. **为什么开始**：T2 只读核验在 `THM-01／THM-03／AGT-24／LSE-07／CTX-27` 找到四条硬假公式和一条空真公式；用户 2026-12-04 批准五条全部按 T2 建议修。
2. **干了什么**：五条各一笔提交；每条都补了永久见证夹具、身份申报和 E1 证据包，并逐条代签。生成面最后另起一笔重渲。
3. **结果如何**：五条原反例均已转成修后对照；`derive_check` 198 边红 0／判不了 0，`witness` 735 条 764/764，`lean_sketch --all --semantic` 15 本全 typed、降级 0，`generated/lean` 无 `sorry`。
4. **结果如何**：`taskbook close --base master` **0/7 项红**；其第二趟总门禁 **33/33 绿**。未合并，交主编排验收。

> 效果归因：五条同批整体记 **confounded**；每条反例的修后对照只证明该条局部修复，不把五条合并后的总效果归给某一条。

---

## 一、逐条改前／改后

### 1. THM-01：一涨一落按同一潮、同一闭包计数

**改前**

```text
dag(G) → count(flow.all) + count(ebb.all) = 2 * count(edge.all(G)) ∧ recompute_count(u) ≤ 1
```

**改后**

```text
dag(G) → (count(flow.all(x)) + count(ebb.all(x)) = 2 * count(edge.all(closure(G, x))) ∧ ∀ u . u ∈ closure(G, x) → recompute_count(u) ≤ 1)
```

**T2 反例与现在为什么不假**

- 原式左边数全历史 `flow.all/ebb.all`，右边数全图 `edge.all(G)`；三边全图只波及 `d1` 时，单趟 `0+0 ≠ 2×3`。
- 修后 `flow.all/ebb.all` 都按潮 `x` 取本趟切片，边集也取 `closure(G,x)`；同一子闭包变成 `0+0 = 2×0`。
- 多轮原反例 `flow=4/ebb=4/edge=2` 也不再混算：每潮各数自己的切片与闭包。
- 永久夹具：`TT-41-subclosure`、`TT-41-per-run`；原负例 `TT-42` 仍绿。

**原意是否改变**：没有。仍是“一涨一落、重算不超一次”，只把原文没写出的“同一趟、同一波及面”补全。

**身份波**：`THM-01 si:25ca7556e54df00e → si:6530f50408195a44`；申报 `core/law/rebases/s3-fivefix-thm01.toml`。

**E1**：`ph:070360ee1319a9ad`，七件全过；提交 `fd18bad5`。

### 2. THM-03：失败潮无痕＋陈旧派生都绑到 x

**改前**

```text
¬closed.test(x) → hash(serialize(L1)) = hash(serialize(L0)) ∧ stale.value = derived_value(gloss, version)
```

**改后（同一 fact 内拆合取，未新增 fact_id）**

```text
(¬closed.test(x) → hash(serialize(L_after(x))) = hash(serialize(L_before(x)))) ∧ stale.value(x) = derived_value(gloss_of(x), version_of(x))
```

**T2 反例与现在为什么不假**

- 原式 `L0/L1` 是全局常量，任意失败潮都会被要求“全历史账本无痕”；两条并发失败潮各自写账就会互相证伪。
- 原式 `gloss/version` 被顶层全称量化，`stale.value` 被要求对所有 gloss/version 都相等，等价于把派生量压成常量。
- 修后前后账、陈旧值、gloss、version 全部是 `x` 的函数；失败潮只比较自己的 `L_before(x)/L_after(x)`，陈旧值只由自己的 `gloss_of(x)/version_of(x)` 派生。
- 永久夹具：`TT-26`（前后账哈希不同）、`TT-43`（派生输入改变后陈旧值不等）；`TT-44` 证明第二合取独立成立。

**原意是否改变**：没有。gloss 的两层意思原样保留，只是不再把“这一潮”误写成“全历史”。

**身份波**：`THM-03 si:67855f8cf2717be7 → si:db3bb5075e938c35`；下游 `RT-05 si:f565f6fa5ad36a57 → si:4f39d59e2e227b3b`。申报 `core/law/rebases/s3-fivefix-thm03.toml`。

**E1**：`ph:483f94c3dfa33be5`，七件全过；提交 `bd86bd46`。

### 3. AGT-24：只问本窗口的任务会话

**改前**

```text
silent(t) → (nudged_window(t) ⟺ ¬completed(task))
```

**改后**

```text
silent(t) → (nudged_window(t) ⟺ ¬completed(task_of(t)))
```

**T2 反例与现在为什么不假**

- 原式 `task` 是未登记自由变量；同一个静默且已催的窗口，遇到未完成任务 `k1` 要真、遇到已完成任务 `k2` 要假，模型自相矛盾。
- 修后 `task_of(t)` 唯一取出该窗口的任务会话；`completed` 按 `AGT-19` 收会话 id，不再被任意其它任务的完成态干扰。
- 永久夹具：`C-AGT-24-d` 明确“`k2` 已完成不影响 `task_of(t1)=k1`”。

**原意是否改变**：没有。仍是“全员静默且本窗口活没干完才催”。

**签名**：新增 `task_of : count -> id`（proposed），note 注明出处 `AGT-24` 与 `completed` 的会话口径。`runtime/tests/test_math_governance_b88.py` 的 agent-runtime 前缀钉值随授权改写更新为 `dd57000a…`，14 项实跑全绿。

**身份波**：`AGT-24 si:ed283539a9424a8c → si:708fb4475b554c6a`；下游 `AGT-37 si:0ae8be0ac48fafb4 → si:6e40d0ea66e45585`。申报 `core/law/rebases/s3-fivefix-agt24.toml`。

**E1**：`ph:bdd860979d52a2a1`，七件全过；提交 `a04693d0`。

### 4. LSE-07：同键 FIFO 用次序表达，取消绑回本键

**改前**

```text
queue(k) ⟺ (∀ x . queued(k, x) → pos(k, x) = seq(x)) ∧ (∀ x . cancel(x) → seq(x) > seq(target(x)))
```

**改后**

```text
queue(k) ⟺ (∀ x . ∀ y . queued(k, x) ∧ queued(k, y) ∧ seq(x) < seq(y) → pos(k, x) < pos(k, y)) ∧ (∀ x . cancel(x) ∧ key(x) = k → seq(x) > seq(target(x)))
```

**T2 反例与现在为什么不假**

- `pos` 是队列位次，`seq` 是逐键账行号；服务过 `admitted(seq=1)/released(seq=2)` 后，新排队项 `seq=3` 的 `pos=1`，原第一合取 `1=3` 必假。
- 修后第一合取改说“同键 `seq` 在先则 `pos` 在先”，这才是 FIFO；单元素队列自然成立，不再要求位次等于行号。
- 原第二合取不含 `k`，别键一次取消越序会把所有键一起判翻；修后用既有 `key(x)=k` 绑定，且未改 `cancel` 的元数，`LSE-14` 等其它公式不受影响。
- 永久夹具：`C-LSE-07-d`（`pos=1/seq=3` 修后真）、`C-LSE-07-e`（`k2` 取消越序不翻 `k1`）。

**原意是否改变**：没有。仍是“同键先来先服务、取消不越目标准入”，只把 `pos=seq` 这个错误等式改成真正的次序关系。

**签名 note**：`pos` 钉为“同键按 seq 升序、从 1 起的位次”；`seq` 钉为“逐键唯一到达序，跨键不可比”；`key` 注明消费／排队键。

**身份波**：`LSE-07 si:19840dae047f1543 → si:243bd0bb8026a317`；申报 `core/law/rebases/s3-fivefix-lse07.toml`。

**E1**：`ph:cefbefb1a022664e`，七件全过；提交 `cbfac94f`。

### 5. CTX-27：预算前件回到装配前

**改前**

```text
ctx_tokens(ctx(a,t)) > budget(a) → (lossless_tried(a) ∧ (lossless_ok(a) → ¬summarized(a)))
```

**改后**

```text
ctx_tokens(sections(a,t)) > budget(a) → (lossless_tried(a) ∧ (lossless_ok(a) → ¬summarized(a)))
```

**T2 反例与现在为什么不假**

- 原前件与 `CTX-02/CTX-14` 的装配后预算律互为否定，前件永假，整条空真。
- 修后问的是装配前候选小节 `sections(a,t)` 的 token 数；装配后 `ctx(a,t)` 仍由 `CTX-02/CTX-14` 管，两者不再抢同一个项。
- 永久夹具 `C-CTX-27-d`：装配前 12>10、装配后已压到 8；旧式会空真放行，修后“未试无损”直接判红。

**原意是否改变**：没有。仍是“超预算先搬移，无损够了不许摘要”，只是把触发点放回装配前。

**身份波**：`CTX-27 si:7ebd631d4c7a9348 → si:752dca962b572511`；申报 `core/law/rebases/s3-fivefix-ctx27.toml`。

**E1**：`ph:1ebf7920b88df61a`，七件全过；提交 `01f40d05`。

---

## 二、验收真实输出

### 2.1 `derive_check`

```text
边 198 条：红 0｜黄·已判定未找到反例（非证明）198｜黄·夹具不足以判定 0｜其中带跨案线索 38
同书一致性 15 本：全册同真模型 15｜黄 0
{"tool": "derive-check", "status": "ok", "detail": {"edges": 198, "mode": "strict", "red": 0, "yellow_decided": 198, "yellow_undetermined": 0, ...}}
```

### 2.2 `witness`

```text
夹具 735 条，764/764 项通过｜公式源：mathematical-model／witness
{"tool": "witness", "status": "ok", "detail": {"cases": 735, "failed": [], "selftest": false}, "forms_pending": []}
```

### 2.3 `lean_sketch --all --semantic`

```text
[PASS] agent-runtime｜公式 43｜降级 0｜语义 typed
[PASS] anchor-algebra｜公式 9｜降级 0｜语义 typed
[PASS] blobstore｜公式 5｜降级 0｜语义 typed
[PASS] context｜公式 29｜降级 0｜语义 typed
[PASS] evidence｜公式 5｜降级 0｜语义 typed
[PASS] evolution-control｜公式 8｜降级 0｜语义 typed
[PASS] intent｜公式 27｜降级 0｜语义 typed
[PASS] layer-boundary｜公式 25｜降级 0｜语义 typed
[PASS] lease｜公式 14｜降级 0｜语义 typed
[PASS] ledger｜公式 7｜降级 0｜语义 typed
[PASS] memory｜公式 15｜降级 0｜语义 typed
[PASS] nameplate-registry｜公式 18｜降级 0｜语义 typed
[PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed
[PASS] session-convergence｜公式 7｜降级 0｜语义 typed
[PASS] tide-transaction｜公式 38｜降级 0｜语义 typed
共 15 本：绿 15、红 0
引擎/Lean 判定不一致 0 条（无）
{"tool": "lean_sketch", "status": "ok", ... "degraded": 0, "red": [], "typed_books": [15 本], "fallback_books": [], "legacy_books": []}
```

`grep -R '\bsorry\b' generated/lean --include='*.lean'`：无匹配。

### 2.4 `lawcov`

```text
法源覆盖（lawcov）：基线 55ce17ef..4ea2c763，动了法源面的提交 5 笔
[绿] 5 笔法源提交的变更全部有签核包覆盖
{"tool": "lawcov", "status": "ok", "detail": {"base": "55ce17eff858eed55ede936bb4ad9bc1d4745eb8", "head": "4ea2c763515dd5e21709ae24034abf4464a0a192", "commits": 5, "red_commits": [], "uncovered": 0}, "forms_pending": []}
```

注：`--base master` 首次运行报“基线 master 不是 HEAD 的祖先”，因为开工后 master 被并发推进；本分支实际基底是 `55ce17ef`，上表按真实基底验收。

### 2.5 `signoff check`

```text
151/151 项通过
⚠ 代签授权 1 张有效（m:b52f906d5e9018e0：d 可代 E1/E2，至 2027-03-02，已用 27/500）
{"tool": "signoff", "status": "ok", "detail": {"fixtures": {"pass": 151, "total": 151}, ...}, "forms_pending": []}
```

### 2.6 证书与环境

首轮 `certificates` 因本工作树未装配 mathlib 报 `CONV-01/CONV-07 env_missing`；按仓内脚本装配共享缓存并 `lake build` 后复跑：

```text
证书 45 张（公理 8＋公式级 37），45 绿；红因：证明失败 0／环境缺件 0／未跑 0／axioms 未解析 0；sorry 命中 0
{"tool": "certificates", "status": "ok", ... "failed": [], "sorry": []}
```

### 2.7 运行时治理考题

```text
Ran 14 tests in 43.654s
OK
```

### 2.8 `gates`

并发会话会争写共享门禁账，导致“最新行不是本 HEAD”的形态红。本批用政策件支持的 `SIH_LEDGER_DB` 指向工作树内独立账复验；隔离账最后三行真实读数：

```text
{'commit': '5e4490e3a257f918efba52c81ac66402daf12bd2', 'dirty': False, 'gates': 33, 'failed': ['执法登记', '真机运行时']}
{'commit': '5e4490e3a257f918efba52c81ac66402daf12bd2', 'dirty': False, 'gates': 33, 'failed': ['执法登记']}
{'commit': '5e4490e3a257f918efba52c81ac66402daf12bd2', 'dirty': False, 'gates': 33, 'failed': []}
```

最终趟即 **33 道门全绿**；首趟的 `test_shell_isolation` 单跑 23/23 OK，为并发资源形态抖动，非本批代码红。

### 2.9 `taskbook close --base master`

```text
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-s3-fivefix（分支 当前／基线 master）
基线红名单来源：台账最近一行（commit=d57bb96b）（2 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——9 笔提交；考题件：runtime/tests/test_math_governance_b88.py
  ✓ 泄漏筛（report-only）——命中 5 处（不拦截）
  ✓ 考题实跑绿——test_math_governance_b88:绿
  ✓ gates 两趟对照——第二趟不劣于第一趟（Δ=-1 ≤ 带值 1；红 0 道：无）
  ✓ 补笔检查——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「docs」＋批号描述在位＋主题行合固定模板
  ✓ 预测面对账——本单无预测面（黄·不阻塞）
── 合计：0/7 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "ok", ... "failed": 0}
```

close 在代码封口 HEAD `5e4490e3` 上跑；此后只补本报告文字，代码零变。

---

## 三、边界与未做

- 未改政策方向，只修五条写错或写空的公式；其它公式文本未改。
- `THM-03` 没有新增 `fact_id`；`RT-05` 仅因上游身份变随波。
- `AGT-24` 的 `task_of` 按本册 `completed` 的会话口径补签名；没有改 `completed` 的形参语义。
- `LSE-07` 没有改 `cancel` 的元数，`LSE-14` 的 `cancel(l)` 原样保留；用既有 `key` 绑队键。
- `L0/L1` 仍供 `AUD-06` 使用；`THM-03` 另立 `L_before/L_after`，不波及旧公式。
- 未 merge；未使用 `--no-verify`；未引入 `sorry`。

---

## 四、提交清单

```text
fd18bad5 fix(law): S3 修复 THM-01 单潮闭包计数
bd86bd46 fix(law): S3 修复 THM-03 同潮绑定
a04693d0 fix(law): S3 修复 AGT-24 窗口任务绑定
cbfac94f fix(law): S3 修复 LSE-07 同键序律
01f40d05 fix(law): S3 修复 CTX-27 装配前预算前件
5b29306a chore(s3): 重渲五条修复生成面
4ea2c763 chore(s3): 更新治理考题钉值与修复报告
76e35d22 docs(s3): 补 AGENTS 报告索引与验收读数
5e4490e3 docs: S3 五条修复报告补收口读数
（本笔）docs: S3 最终验收读数（仅报告文字）
```

未 merge；未使用 `--no-verify`；未引入 `sorry`。
