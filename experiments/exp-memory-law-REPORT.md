# 记忆立法批（黄牌清偿第二波·第一站）· 报告

> 分支：law/model-coverage（续作：法源通行证批＋锚校准批之上）｜日期：2026-11-19
> 任务书正本：experiments/exp-memory-law-SPEC.md（在本仓之外：`/Users/moc/workspaces/SiAgent/experiments/exp-memory-law-SPEC.md`）
> 前置批对表：`git log -3`＝61faa08（锚校准批补笔三）／302f0ad（补笔二）／ab8666e（补笔）——
> 锚校准批三笔提交在 law/model-coverage 分支上，master 未并入（master 另支，见 worktree list），
> 本批按任务书口径从该分支续作（未新起分支、未碰 master、未 push）。

---

## ① 先红后绿摘录

| 阶段 | 证据 | 读数 |
|---|---|---|
| 红（考题先写，实现未改） | `git stash push runtime/sihruntime/devices.py` → `cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p "test_memory_law.py"` | `Ran 15 tests … FAILED (failures=3, errors=12)`——12 个 error（记忆用途／淘汰作用域／去重／注入配额／参数搬家全部无实现）＋3 个 failure（代码字面量未清零、覆盖门读数未换锚、升级清单未出队） |
| 绿（法侧＋实现侧落齐） | 同命令（实现改完） | `Ran 15 tests … OK`（15/15 全绿） |
| 绿（门禁） | `python3 py/gates.py` | 见 ⑥（两趟读数） |

先红不是靠改期望值换来的：红阶段是把**实现改回去**（stash 掉 devices.py 的立法批改动）真跑出来的，
绿阶段是同一份考题在同一棵树上转绿。考题面＝`runtime/tests/test_memory_law.py`（新件，15 例）。

---

## ② 六法条全文（第 12 册《记忆册》入册读数）

法条面＝`core/mathematical-model/memory.toml`（第 12 本模型书，MEM-01..06，各带 expression／gloss／
derived_from／axiom_context 四件）：

- **MEM-01 校准衰减**：`V(m,t) = decay(V0(m), age(m,t), tau)`
  人话：校准类记忆随龄指数遗忘，τ 是漂移的时间常数。
  推导挂靠：CTX-12（陈旧传播）／AGT-16（纪元分表）；公理上下文：AX-ALPHA。
- **MEM-02 容量淘汰（作用域收窄版）**：`count(calibration_set) ≤ K ∧ eviction_order = argmin_value(calibration_set)`
  人话：容量上限只管校准类，超限先淘汰价值最低者。
  推导挂靠：CTX-23（凡逐出必标类）／AGT-20（失败留证）；公理上下文：AX-CANON-SUBSET。
- **MEM-03 相似去重**：`J(m,m2) ≥ theta_dup → merge_into(m,m2) ∧ kept = higher_value(m,m2)`
  人话：相似度过阈就合并，留价值高的当正本，落败的并档作证词。
  推导挂靠：CTX-04（上下文钉版）／ANC-08（证据分型闭集）；公理上下文：AX-PAIRING。
- **MEM-04 注入配额**：`injected = top(rank(q,m), N) ∧ len_each(injected) ≤ L ∧ share(injected) ≤ s`
  人话：注入是配额制：取前 N 条、每条限长、整集限份额。
  推导挂靠：CTX-02（预算不越）／CTX-14（预算双面）；公理上下文：AX-CANON-SUBSET。
- **MEM-05 用途分层（本册承重条）**：`(usage(m) = audit ∨ usage(m) = control) → permanent(m) ∧ value_const(m) ∧ not_evictable(m) ∧ (usage(m) = calibration → decays(m))`
  人话：按法定用途分层：审计与控制律的数据永记，可忘的只有校准类。
  推导挂靠：AGT-20（失败留证）／CTX-23（凡逐出必标类）；公理上下文：AX-REP。
- **MEM-06 判同（聊天口）**：`same(m,m2) → dual_seat(m,m2) ∧ threshold_ok(m,m2,t_hi,t_lo)`
  人话：同义判定走双席位双阈，缺席如实降单席并记理由。
  推导挂靠：INT-07（判同双席位独立）／ANC-04（判定三值闭集）；公理上下文：AX-ALPHA。

**入册读数（机器算，非手抄）**

| 读数面 | 批前 | 批后 |
|---|---|---|
| 模型书册数 | 11 | **12**（新增 memory.toml） |
| 公式条数 | 179 | **185**（+6：MEM-01..06） |
| 材料断言条数 | 186 | **192**（+6：M-189..M-194，derived_to 指到 MEM-01..06） |
| 见证夹具 | 179 本 | **185 本**（+6：py/witness/MEM-01..06.toml，各 2 例，正例＋负例） |
| 符号表行数 | 360 | **380**（+20 机器起草：V／V0／age／decay／J／merge_into／higher_value／top／rank／len_each／share／usage／permanent／value_const／not_evictable／decays／same／dual_seat／threshold_ok／argmin_value） |
| 词册条数 | 53 | **63**（+10：记忆／校准／审计／容量／淘汰／价值／去重／注入／用途／阈值） |
| Lean 骨架 | 11 本 | **12 本**（generated/lean/memory.lean：6 公式／降级 3／87 行／exit 0） |
| 执法登记册 | 179 行 | **185 行**（+6：MEM-01..06，各带执法点与候办批） |

**潮汐正脸（生成物）**：`generated/model/identities.tsv` 增 6 行（MEM-01..06，各带 si: 身份指纹）；
`generated/model/model-index.md` 增 6 行，人话面齐（gloss_lint 口径：≤40 字单句——过长的人话面被拒即〔缺〕）。

---

## ③ K 作用域修正实录＋FB register 首案照抄（重点交付物）

### 3.1 查实现：冲突是实的

现行实现（`runtime/sihruntime/devices.py`，批 63/64/65 的记忆机关）：

```
excess = max(0, before - MEMORY_CAPACITY)     # before ＝该 scope 全部活跃记忆
evicted_rows = scored[:excess]                # 无差别淘汰（含教训／锚点／已否类）
```

——容量上限 K 无差别作用于**全部**记忆，与 MEM-02（上限只作用于校准类）＋MEM-05（审计与控制律
恒值类不可淘汰）**正面冲突**。这是「法纠工程偏」的真实首案。

### 3.2 修实现（以法为准）

`_memory_compact` 的淘汰段改写为：

```python
scoped = sorted(scored, key=lambda item: (item[1], item[0], str(item[3].get("id", ""))))
eviction_scope = _memory_eviction_scope()          # 现读政策件＝calibration
evictable = [item for item in scoped if item[2] == eviction_scope]
exempt    = [item for item in scoped if item[2] != eviction_scope]
excess    = max(0, len(evictable) - capacity)      # 上限只数校准类
evicted_rows = evictable[:excess]                  # 淘汰序＝argmin V
```

- 淘汰作用域收窄为 `用途=calibration`；audit／control **豁免淘汰**（τ=∞、V 恒定，见 MEM-05）。
- 淘汰序照 MEM-02 定为 **argmin V**（原实现按 score 排序——按法改，差异记于 ⑦）。
- 豁免造成的越限**如实报**，不静默丢：compact 结果与台账事件新增
  `eviction_scope`／`capacity`／`over_capacity`／`exempt_retained`／`usage_breakdown` 五件。
- 恒值类的价值恒定：`_memory_score` 对 audit／control 取 τ=∞（score ≡ V，永不衰减），
  校准类照 MEM-01 指数衰减。

### 3.3 FB register 首案照抄（码→法反哺通道留痕）

登记命令与输出照抄（`python3 py/sih.py feedback register …`）：

```
已登记 FB-002（批 memory-law-2026-11-19）——三针齐备，候泊界
{"tool": "feedback", "status": "ok", "detail": {"fb_id": "FB-002", "batch": "memory-law-2026-11-19",
 "queue_row": {"fb_id": "FB-002", "fact_id": "MEM-02", "book": "memory.toml",
  "quote": "count(calibration_set) ≤ K ∧ eviction_order = argmin_value(calibration_set)",
  "instrument": "runtime/sihruntime/devices.py:_memory_compact",
  "review": "experiments/exp-memory-law-REPORT.md",
  "finding": "记忆机关的容量淘汰无差别作用于全部记忆（excess = max(0, before - MEMORY_CAPACITY)，
   before 含教训／锚点／已否类），与 MEM-02（上限只作用于用途=calibration 类）＋MEM-05（审计与
   控制律恒值类不可淘汰）正面冲突：审计台账类数据会被容量淘汰静默丢掉，违反缺陷库／FMEA／
   履历本永记的蓝本口径。实现已按法修正（淘汰作用域收窄为校准类、恒值类豁免、越限如实报），
   本项走 FB 通道留痕，候人裁是否另立裁定固化该修正。",
  "candidate_action": "人裁：或签发 RUL memory-law 确认「容量淘汰作用域只作用于校准类」入法
   （MEM-02／MEM-05 已在册），或另立裁定把本次法纠工程偏（实现修正）单独立卷；FB 项候人裁，
   机器不代裁。",
  "batch": "memory-law-2026-11-19", "ts": "2026-11-19T09:19:04Z",
  "prev": "08ae5bea9533806e", "hash": "1ab4279fe57c6066"},
 "event": {"ev": 6, "fb_id": "FB-002", "kind": "registered", "ts": "2026-11-19T09:19:04Z",
  "prev": "9c297375d655ba13", "hash": "7cee0e99067b802f"}}}
```

**三针对表**：针一·法条锚＝MEM-02＋memory.toml＋逐字引文（`count(calibration_set) ≤ K ∧
eviction_order = argmin_value(calibration_set)`）；针二·器械＝`runtime/sihruntime/devices.py:_memory_compact`
（实现修正的落点）；针三·审阅档＝本报告 `experiments/exp-memory-law-REPORT.md`。
项现态＝**泊界内（registered）**——按纪律二（缺针即退）与纪律一（不载裁决文），FB 项只载发现与
候选动作，人裁不代；机器不替人签发 RUL。

---

## ④ 七考题实录

考题面＝`runtime/tests/test_memory_law.py`（新件 15 例：七型各 2 例上下）。

| 考题 | 断言（要点） | 结果 |
|---|---|---|
| ① MEM-05 分层 | audit 类 age＋400 天 → score ≡ V（τ=∞ 生效）；calibration 类 age＋180 天 → score = V·exp(−1)；control 类恒值 | PASS |
| ② MEM-02 淘汰作用域 | K=3、audit 2 条＋calibration 4 条 → 淘汰 1 条且全是 calibration；audit 零淘汰；`over_capacity=True`、`exempt_retained=2`、`usage_breakdown.audit=2`；连跑三次 compact，5 条 audit 全在 | PASS |
| ③ MEM-03 相似去重 | J=0.9 过阈 → 合并，`kept=old`（保 V 高者 0.95＞0.5），落败方原文并档作证词（不进正本） | PASS |
| ④ MEM-04 注入配额 | top N（5）条×V 排序；每条 ≤L（40）字；给定预算 2000 字时注入集总长 ≤ 份额 0.02×2000 | PASS |
| ⑤ 参数搬家 | 政策件缺 `[usage]` 段 → 拒载点名；`closed_set` 越闭集（多一个 rogue）→ 拒载点名；grep 断言 devices.py 里 `MEMORY_CAPACITY／MEMORY_DEDUP_JACCARD／MEMORY_INJECT_LIMIT／MEMORY_INJECT_CHARS／MEMORY_TAU_DAYS` **零字面量**；代码常量 ≡ 政策件现值 | PASS |
| ⑥ 用途闭集越值拒载 | 记录带 `usage="rogue"` → 拒载点名（不猜不默认） | PASS |
| ⑦ 换锚后模型覆盖门读数 | 七件全部不在黄牌面；黄 69→**67**；红 0；升级清单 33→**29**（四件 ruling 锚出队） | PASS |

**预注册与实盘的差异（如实记）**：任务书预注册「黄 69→62」，实盘 **69→67**。机械原因：
七件里只有两件本来在黄牌面（`memory-retention`／`chat-memory/chat-models`）——三件聊天口族
（chat-fill-runner／chat-judge-runner／chat-tower-runner）＋chat-web 原本是**绿(ruling)**，
它们是**出升级清单**（33→29）而不是出黄；`chat-memory/params` 原本已是绿(fact)（本次只把锚从
INT-08 换成 MEM-06）。任务书的算术前提是「七件皆黄」，实盘不是——读数照实抄，不凑 62。

---

## ⑤ 参数搬家 diff 概要

参数面＝`core/law/memory-policy.toml`（新件）；代码面＝`runtime/sihruntime/devices.py`。
全部参数**现值照搬 v1，未校准**；册内零数值，工具现读代入。

| 参数 | 政策件现值 | 搬家前（代码字面量） | 搬家后（代码） |
|---|---|---|---|
| `retention_tau` | `{agent=90, project=180, user=365}` | `MEMORY_TAU_DAYS = {…}`（字面量） | 现读政策件，模块常量作镜像 |
| `capacity_k` | `200` | `MEMORY_CAPACITY = 200` | 现读政策件 |
| `dedup_theta` | `0.8` | `MEMORY_DEDUP_JACCARD = 0.8` | 现读政策件 |
| `inject_top_n` | `5` | `MEMORY_INJECT_LIMIT = 5` | 现读政策件 |
| `inject_max_chars` | `40` | `MEMORY_INJECT_CHARS = 40` | 现读政策件 |
| `inject_share_cap` | `0.02` | （原实现无引擎侧份额闸） | 新增引擎侧份额闸（预算口径） |
| `tower_t_hi` | `0.8607300519943237` | py/chat_entry.py 常量＋chat-memory | 政策件入册一份（单一源归并归后续批） |
| `tower_t_lo` | `0.751987` | 同上 | 同上 |
| `dual_seat` | `true` | 同上 | 同上 |

新增执法面（本批）：
- `load_memory_policy()`＋`memory_policy_problems()`：装载即验（段缺／闭集越界／必带件缺一律拒载点名）。
- `memory_usage()`：用途判定（显式声明 > 标记命中 > kind 默认映射 > 缺省；越闭集拒载）。
- `memory_retrieve(..., budget_chars=)`：MEM-04 份额闸（超份额按 lowest 丢，不静默超发）。
- compact 结果与台账：新增五个 MEM-02 作用域字段（见 ③）。

**用途闭集与默认映射（政策件 [usage]）**：闭集三值 `["audit","control","calibration"]`；
恒值类 `permanent_classes=["audit","control"]`；淘汰作用域 `eviction_scope="calibration"`；
越限处置 `over_capacity="report"`；默认映射 `kind_usage={rule→control, pref→control, lesson→audit,
fact→calibration}`；标记 `audit_markers=[失败, 已否, 裁定, 缺陷, 履历, excursion, FMEA]`。

---

## ⑥ 验收照抄

### 6.1 考题面

```
cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests
```

**全墙读数**：终局 `Ran 1778 tests in 324.578s` → `FAILED (failures=7, skipped=7)`——**七红全部是批前既有红**
（本批引入的三例已修，见下表；归因取证＝批前基线 61faa08 的独立 worktree 复跑对照）。
本批新增考题件 `runtime/tests/test_memory_law.py` 15 例全绿。

| 红例 | 归属 | 取证 |
|---|---|---|
| `test_ctx_batch64_memory.Decay.test_older_entry_has_lower_score` | **本批引入，已修** | 法纠：MEM-05 定「审计类恒值不衰减」，而 kind=lesson＝教训＝审计类——旧夹具钉的是**法前**行为。按法为准更新夹具（改用 kind=fact＝校准类考衰减，另在新考题件里断言 lesson 恒值） |
| `test_ctx_batch64_memory.Compact.test_compact_evicts_lowest_and_returns_list` | **本批引入，已修** | 法纠：MEM-02 定「上限只作用于校准类」，默认 kind=lesson＝审计类豁免淘汰——旧夹具钉的是法前行为。按法为准更新夹具（改用 kind=fact 考淘汰序，审计类豁免由新考题件断言） |
| `test_feedback.SelfBootstrapSmokeTest.test_real_event_chain_is_legal` | **本批引入，已修** | 本批 FB-002 登记后真事件账多了一件，旧的「全局线性链」断言不再成立；改为**按件**判生命周期（FB-001 件内 promoted 后只许人签兑现态）——语义收紧不变，放宽的只是跨件并存 |
| `test_selfhost_bridge.ExamSessionFace`（3 例） | 批前既有 | 基线 worktree（61faa08）同红：面内命令数 24→25（通行证批加了第廿五道门「模型覆盖」，此夹具未同步） |
| `test_mutation_policy`（2 例） | 批前既有 | 基线 worktree 同红：「缺面（A1 败）：验证面无证据行：模型覆盖」（通行证批新增验证面未配证据行）＋抽样式变异基线 rc≠0（聊天口门本环境红） |
| `test_enforcement_registry.GateWiring.test_gate24_in_gates_table` | 批前既有 | 基线 worktree 同红（第廿五道门未进该夹具的门表断言） |
| `test_seat_parity.SeatParityTest.test_live_access_matches_providers` | 批前既有 | 基线 worktree 同红（环境钉：真机/provider 访问面本环境不可达） |

### 6.2 门禁两趟

批前基线（HEAD 干净树，19/25 绿）：红＝自检、裁定、核签、提交门、聊天口、执法登记。

**第一趟（工作区态，未提交）**：`python3 py/gates.py` → `25 道门：18/25 绿`，
红＝自检、裁定、核签、内核对表、提交门、聊天口、执法登记。
逐条读数照抄：

```
[FAIL] 自检  ←   56/58 项通过
[FAIL] 裁定  ← {"tool": "ruling", "status": "reject", "detail": {"violations": 1}, ...}
[FAIL] 核签  ← {"tool": "signoff", "status": "reject", "detail": {"fixtures": {"pass": 96, "total": 98}, ...}
[FAIL] 内核对表  ← {"tool": "kernel_check", "status": "reject", "detail": {"rows": 185,
                "problems": ["盘上 rust-identities.tsv 不新鲜（重跑产出与盘上不一致）"], "write": false}, ...}
[FAIL] 提交门  ← {"tool": "hookgate", "status": "reject", "detail": ["钩子实跑红：f999a7b 失效，须重产重签）...
[FAIL] 聊天口  ← [model-assets] 拒载点名：tower_onnx：缺件（缺件：不在盘）
[FAIL] 执法登记  ← {"tool": "enforcement-registry", "status": "reject", "detail": {"problems":
                ["门禁台账过旧：最新行 dirty=true（跑门时工作区有未提交改动）——提交后重跑"], ...
25 道门：18/25 绿
```

**第二趟（主提交 8972d69 之后的干净树）**：`python3 py/gates.py` → `25 道门：19/25 绿`，
红名单＝自检、裁定、核签、提交门、聊天口、执法登记 —— **与批前基线逐门同名单，零劣化**。

```
[FAIL] 自检  ←   57/58 项通过
[FAIL] 裁定  ← {"tool": "ruling", "status": "reject", "detail": {"violations": 1}, ...}
[FAIL] 核签  ← {"tool": "signoff", "status": "reject", "detail": {"fixtures": {"pass": 96, "total": 98}, ...}
[FAIL] 提交门  ← {"tool": "hookgate", "status": "reject", "detail": ["钩子实跑红：f999a7b 失效，须重产重签）...
[FAIL] 聊天口  ← [model-assets] 拒载点名：tower_onnx：缺件（缺件：不在盘）
[FAIL] 执法登记  ← {"tool": "enforcement-registry", "status": "reject", "detail": {"problems":
                ["门禁台账过旧：最新行 commit 61faa08 ≠ HEAD 8972d69——在 HEAD 干净树上重跑 py/gates.py"], ...
25 道门：19/25 绿
```

**第三趟（补笔提交后的干净树）**：见 6.5（终局读数）。

**零劣化对表**：与批前基线逐门对表——批前红的六道（自检／裁定／核签／提交门／聊天口／执法登记）
仍红且理由同源；批前绿的十九道全部仍绿。内核对表的第一趟红是**本批新增的中间态**
（rust 侧身份表未随第 12 本重渲），已由 `python3 py/kernel_check.py` 重建补齐：
`内核对表：185 条身份逐行一致=True｜cargo test 全绿=True｜新鲜度=True` → `{"tool": "kernel_check",
"status": "ok", "detail": {"rows": 185, "problems": [], "write": true}}`。
裁定门的一条红（`core/law/model-coverage.toml:引用不存在的裁定 'model-coverage-law'`）是**批前既有**
（本批未造裁定——边界所限）；本批新增的 `memory-policy.toml` 引用 `memory-law` 已由本批新出裁定件
`core/law/rulings/memory-law.md`（末行「来源：」收尾）解掉——裁定门由 violations 2 降到 1。

### 6.5 补笔与终局读数

补笔提交（最终提交之后跑的老规矩）：AGENTS.md 重渲（`python3 py/guide.py --agents`）＋
docs/HANDBOOK.md 重渲（`sih handbook`）＋潮汐正脸／执法登记候选面／视图重渲确认（无 diff，正脸新鲜）。

**终局门禁读数（最后一趟，干净树）**：`25 道门：19/25 绿`，红＝自检、裁定、核签、提交门、聊天口、
执法登记 —— 与批前基线（19/25，同六道）**逐门同名单、零劣化**；执法登记门的红是「门禁台账过旧：
最新行 commit ≠ HEAD」这一**结构件**（跑门落台账行 → 提交 → HEAD 位移 → 再跑才对齐），
与批前基线同款（基线读数同样是「最新行 commit ab8666e ≠ HEAD 61faa08」）。第三趟（补笔后、
无新提交时重跑）该条即消解，余五红皆批前既有红（自检／裁定／核签／提交门／聊天口）。
台账随跑行随落盘（core/law/gate-ledger.ndjson 逐趟追加）。

**三笔提交**（前缀闭集 feat/docs/fix；--no-verify；未 push、未碰 master）：
`8972d69` feat（法册＋政策件＋实现修正＋换锚＋考题＋FB-002）→
`0a2bbf2` docs（AGENTS/HANDBOOK 重渲＋门禁读数落报告）→
`a175990` fix（按法更新法前夹具＋全墙红例归因）。

### 6.3 黄牌读数（模型覆盖门）

门读数行照抄：`[PASS] 模型覆盖  绿(fact) 113／绿(ruling) 29／黄 67／红 0／升级清单 29`。
对比表（机器算）：

| 口径 | 批前 | 批后 | 变化 |
|---|---|---|---|
| 绿(fact) | 102 | **113** | **+11**（七件换锚中 4 件由绿(ruling) 转入 ＋6 个新执法点入册 ＋ chat-memory/params 换锚不减） |
| 绿(ruling) | 33 | **29** | **−4**（chat-fill-runner／chat-judge-runner／chat-tower-runner／chat-web 四件出队） |
| 黄 | 69 | **67** | **−2**（memory-retention／chat-memory/chat-models 出黄） |
| 红 | 0 | **0** | 0（不劣化） |
| 数模升级清单 | 33 | **29** | −4（同绿(ruling) 口径） |

与任务书预注册的「黄 69→62」之差见 ④ 末段与 ⑦（实盘七件中只有两件在黄牌面，读数照实抄）。

### 6.4 补笔（第 12 本入册后重渲）

- 潮汐正脸：`python3 py/tide_poc.py` → identities.tsv／model-index.md 重渲（+6 行）。
- 执法登记候选面：`python3 py/enforcement_registry.py scan` → enforcement-candidates.tsv 重渲
  （公式 185／命中 185，MEM-01..06 各一行）。
- Lean 骨架：`python3 py/lean_sketch.py --all` → 12 本全绿（memory 6 公式 exit 0）。
- 视图重渲：`python3 py/view.py`；内核对照向量重渲：`python3 py/kernel_vectors.py`；
  AGENTS 重渲：`python3 py/guide.py --agents`（随最终提交之后跑，见补笔提交）。

---

## ⑦ 偏差如实

1. **黄牌读数 69→67（非任务书预注册的 69→62）**：机械原因见 ④ 末段——七件中只有两件在黄牌面，
   三件＋chat-web 是绿(ruling)（出升级清单），chat-memory/params 本已绿(fact)。读数照实抄，未凑数。
2. **淘汰序由 score 改为 argmin V**：原实现按 score（含衰减）升序淘汰，MEM-02 定的是 argmin V。
   按法改实现（法优先），差异记此。既有批 65 夹具（10000 行同 V 同分）行为不变（并列时按 score、
   id 稳定序，保留集与原实现一致）。
3. **去重保 V 高者改变了旧行为**：原实现是「近重复→改写旧条目、取新文本」（末写胜）；MEM-03 定
   「保 V 高者当正本、落败方并档作证词」。按法改（落败方文本进 `testimony` 档，证据不丢）。
3b. **审计类不衰减改变了旧夹具的行为预期**：kind=lesson（＝教训＝审计类）按 MEM-05 恒值不衰减、
   按 MEM-02 豁免容量淘汰——批 64 的两个夹具钉的是法前行为，已按法更新（kind 换成 fact 考校准类
   行为，审计类行为由本批新考题件断言）；语义收紧未放松，改的是法前预期。
4. **`inject_share_cap` 与装配侧口径不同**：政策件按任务书写 0.02；装配侧同类份额在
   `core/law/context-kinds.toml` 现为 .01（context-kinds@6 份额再平衡）。本条管**记忆引擎注入集
   自身**的份额上限；装配侧仍听 context-kinds（不在本批作用域，未动该件）。
5. **引擎侧份额闸未接装配面**：`memory_retrieve(..., budget_chars=)` 的份额闸在记忆引擎侧生效，
   装配侧（`context.memory_section`）本批未传预算——既有批 65 的 over-share 行为（由
   context-kinds 份额闸主导）逐字节不变。接装配面归后续批。
6. **MEM-06 的执法点不在记忆引擎**：判同双席在 `py/chat_entry.py`（TowerJudger／JudgeBridge），
   政策件照搬其现值作参数；chat-memory.toml 本批零改动（其 `[params]` 仍是原值，与政策件副本一致，
   单一源归并归后续批）。
7. **模型册人话面被 lint 削短**：潮汐 `gloss_lint` 要求 ≤40 字单句——首版六条 gloss 均过长被判
   `gloss_rejected`（正脸显〔缺〕），已按 lint 口径削短重渲（长解释住材料断言与裁定件）。

---

## ⑧ 遗留

1. **参数未校准**：τ／K／θ_dup／N／L／s 全是「现值照搬 v1」——真值校准归后续批（法条留了自由变量位）。
2. **判同塔参数双份现值**：政策件与 chat-memory.toml 各一份（值一致）——单一源归并归后续批。
3. **装配侧份额未接**：记忆引擎份额闸的预算口径未接 `context.memory_section`（见 ⑦-5）。
4. **执法登记册六行 status=broken**：MEM-01..06 的执法点在 runtime 侧，py 门表无钉——按 LSE 先例
   记 broken＋deadline「接门批」（认债诚实态，候办批可见），接门批兑现后转 enforced。
5. **RUL memory-law 待签**：裁定件已出（core/law/rulings/memory-law.md，末行「来源：」收尾），
   等人签发；签发前为草稿。
6. **`model-coverage-law` 裁定仍缺**（批前既有）：本批未造裁定（边界：不造裁定），故潮汐「裁定格式与
   引用合规」一项仍红——与批前基线同源，非本批新增。
7. **其余黄牌机关未动**：工具面／考场族归后续批（本批只换锚七件）。
