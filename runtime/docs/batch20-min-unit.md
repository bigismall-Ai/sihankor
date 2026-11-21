# 批⑳甲：形状闸 min() 语义＋单元定标 12000＋窗口三档入册（2026-11-21）

用户裁定原文（2026-11-21）：「比例和绝对值都要设置，取最小值运行。正常的窗口上下文的窗口推荐是 512K，可以调节到 1M 或者 256K。」

配套背景：tool-result 单元 4000 太紧的实证已有两份独立证据——①红蓝线 RERUN92（10614 病历：
480 行文件 6k token 被转指针，写手段读循环十几单全败；同模型开卷整份给料能过）②benchmark 线烟考
四败局（13033/10554/3069/3993 同款段读循环）。未签提案
`experiments/ctx-compiler-redblue/PROPOSAL-TOOLRESULT-UNIT.md`（提案人 D 席 2026-11-11）今日由用户
裁定签核，按本工单落地。

---

## 一、改动点（三个件，各司其职）

### 1. 法册 `core/law/context-kinds.toml`（不在 runtime 仓 git 内；实测路径 `/private/tmp/core/law/context-kinds.toml`）

- `tool-result` 单元上限 `unit_budget_tokens = 4000 → 12000`（定标数），该 kind 的 note 同步写明
  定标出处与生效口径。
- 头部新增**裁定块**（法源口径，装配器只按此求值）：
  - **生效语义＝单份材料执法上限 `min(unit_budget_tokens, budget_share × 本轮装配预算)`**——两道闸
    并存、取最小：单元闸管「一份材料多大」，份额闸仍管「该类合计占多少」（合计超 share×budget 照旧
    drop 留痕 why=over-share，**不因 min() 改变**）；min() 只改「单元闸何时触发」，不改「触发后怎么办」。
  - 份额覆盖（批 15 `share_overrides`）同享本语义：覆盖后的份额代入上式。
  - **定标**：tool-result 4000→12000＋两份独立实证出处（RERUN92 病历 10614／烟考四败局
    13033·10554·3069·3993）＋提案出处。
  - **窗口三档政策**：推荐 512K，可调 1M／256K——**引擎服务窗口，非本册数值**；本册只记政策与档位。
- `[registry]`：`schema = context-kinds@6 → @7`，`revision = coldhot-r2 → min-unit-2026-11-21`
  （`calibration` 一字未动——`test_ctx_replay_check` 钉着 `uncalibrated-v1`）。
- 份额合计仍 1.00；其余 16 种 kind 取值一字未动；注册表指纹随全文重算（预期变化，非漂移）。

### 2. 执法面 `py/context_assembler.py`（同件在 `/private/tmp/py/context_assembler.py`）

- 新增 `_effective_unit(unit, cap)`＝`min(unit, max(1, cap))`；`cap`＝该类份额×本轮装配预算
  （份额覆盖代入覆盖后的值）。
- `assemble()`：装箱前先算 `caps[kind] = floor(budget × 该类有效份额)`，收料时把
  `unit_limit = min(单元, cap)` 传给 `_make_card()`——**单元闸的生效阈值**即由此定。
- `_make_card()`：`over` 判据由「超单元」改为「超生效上限」；**超限处置一字未改**（转指针卡：
  原文落物件库、卡带 ref／preview、kind 不换装）；「无 ref（指针指空）即拒装」与「强内联即拒装」
  两个出口保留；错误串带上生效上限与来源（`超单元预算（… > …；生效上限＝min(单元 …, 份额×本轮预算)）`，
  旧 needle「单元预算」仍在串内）。
- **份额闸逐字未动**：cap 口径、drop 策略、逐出留痕（why=over-share／over-count／over-total）、留痕闭集
  校验，全部照旧。
- 头注同步：CTX-16 那条声明改写成 min() 口径（声明—执法对表同步，不留「头注说一套、代码做一套」）。
- 自检夹具（`--check`）里批 15 那条用例随新口径调整：覆盖值 `.15`→`.25`（cap 25），
  保住「份额闸按 cap 逐出并留痕」这条断言的意图，不把 min() 语义混进同一条断言里（min() 另由本批
  考题钉）。自检 108 项全绿。

### 3. runtime 对齐 `sihruntime/context.py`

- `LONG_TEXT = 16000 → 48000`（＝12000 token×4 字符，comment 同步改写出处：context-kinds@7 定标）。
- **生产侧对齐（防闷杀复发）**：`task_section()` 的判据由「单元上限」改为
  `min(单元, 份额×本轮预算)`（同 intent-tree 既有写法），`build_sections()` 把 `budget` 传进去。
  理由：装配器按生效上限判超限，生产侧必须照同一口径先转指针，否则会出现「生产侧按单元放行、
  装配器按份额值判超限却无 ref」的拒装——那正是批 18 拆掉的开局闷杀换个形状回来。
  （task 不在批 15 份额覆盖表内 → 生产侧与装配器同值。）
- 头注补批⑳甲四条（生效上限、定标、LONG_TEXT 随动、生产侧对齐；窗口三档是引擎侧窗口、非本件数值）。

---

## 二、考题（随批扩 9 道，新增文件 `tests/test_ctx_batch20_min_unit.py`）

| # | 题目 | 断言要点 |
|---|---|---|
| ① | 大箱（预算 200k）：tool-result 单份 15000 token | min 选中单元 12000 → **转指针卡** |
| ② | 小箱（预算 32k）：单份 8000 token（≤单元） | min 选中份额值 5120 → **单份即转指针**（旧口径是「按单元放行、等合计超限被丢弃」）；断言该节**不在 dropped 里**（在场） |
| ③ | 大箱 tool-result 8000 token（>旧 4000、≤新 12000） | **全文在场**（mode=inline，content 逐字在场）——本次治病的直证 |
| ④ | 份额合计超限（32k，两节各 4000） | 后一节 drop 留痕 `why=over-share`、policy=summarize（回归） |
| ⑤ | 指针卡回归 | preview 逐字出自 ref 原文、ref 以 `artifact:` 在场、**kind 不换装**、preview ≤ 法册预览上限 |
| ⑥ | `share_overrides` 路径 | 覆盖 tool-result→.05（cap 1600）时 2000 token 单份即转指针；不覆盖则同一节内联；覆盖表回记 |
| ⑦ | 法册定标值 | tool-result 单元＝12000（读注册表，不自造数） |
| ⑧ | 法册头注记着裁定 | 头注含 min() 口径、512K／1M／256K、2026-11-21 |
| ⑨ | runtime 对齐 | `LONG_TEXT == 12000×4 == 48000` |

**防过拟合**：min() 是形制语义（两道闸取小），零题目知识；12000 是定标数（据两份实证＋用户裁定），
不是任何一道考题的特判——考题里没有一题依赖具体题面/仓库/题号。

**随批同步更新的旧考题**（旧断言编码的是 4000/16000 那套对齐，随裁定失效，非新 bug）：
- `tests/test_ctx_batch6_dump.py`：三处——大 dump 样本由 19000 字加到 52000 字（超新 LONG_TEXT
  48000），「总预算给大也不许内联」改成「超生效上限 min(12000, 份额×预算) 必须转指针」，
  强内联拒装用例同样换大样本。
- `tests/test_ctx_batch5_expand.py`：expand 取回的整块改按**生效上限**（min(12000, .16×4000)=640）
  断言「超它就转指针」，不再拿 LONG_TEXT 当标尺（expand 上限 20000 字 < 新 LONG_TEXT）。
- `tests/test_ctx_cold_hot.py`：两处夹具改按新口径造「被挤」——单节必须 ≤ 生效上限、
  靠**合计**超份额才留痕（over-share／cold-summary-over-share），不再拿「单节超单元却无 ref」
  去撞拒装出口。

---

## 三、家族结果

| 家族 | 结果 |
|---|---|
| 新考题 `test_ctx_batch20_min_unit.py` | **9/9 绿** |
| 装配器自检 `python3 py/context_assembler.py --check` | **108 项全绿**（含装配器自带负例） |
| runtime ctx 家族 `test_ctx*.py` | 见下（基线对照） |
| `py/gates.py` | 见下 |

### 基线对照（整墙逐模块对照法）

- 基线＝`/private/tmp/baseline-b19c`（改动前 runtime 树）＋改动前法册/装配器副本
  （`SIH_CONTEXT_KINDS`／`SIH_CONTEXT_ASSEMBLER` 指到改动前原件），跑法与改后逐条同口径。
- 改后新增红项：**0**（本批修完三处旧断言后，两次红项清单逐条同集）。
- 基线既有红＝**99 条**（10 failures＋89 errors），逐条同集、与本批无关：法线接门批既有红
  （典型：`test_ctx_cold_hot.SharePlacement.test_eighteen_kinds_and_sum_is_one`（法册 17 种 vs 断言 18）、
  `test_ctx_loop` 的 route-pointer 两道（法册未在册 route-pointer 种）、`test_ctx_batch84_memcli`
  的 CLI 退出码），**不在本批范围**（route-pointer 属批⑱未签件，本批不动）。

---

## 四、考场机待验清单（真机 13 题对表，由主编排在考场机执行）

1. **病愈直证（红蓝线 RERUN92 同款）**：10614 病历同款「480 行文件」读循环——开卷整份给料，
   验 6k token 的工具输出**全文在场**（不再被转指针），十几单不再全败。
2. **烟考四败局复跑**：13033／10554／3069／3993 同款段读循环，在新单元下过一遍。
3. **大箱（512K 档）**：单份 15k token 的工具输出仍转指针（min 选单元），确认指针卡
   preview 逐字、ref 在场、kind 不换装、expand 取回逐字一致。
4. **小箱（32k 档）**：单份 8k token 的工具输出**单份即转指针**（不再等合计超限被丢弃）；
   确认模型侧仍能用 expand 取回。
5. **小箱份额闸回归**：同类多份材料合计超 share×budget → 仍 drop 留痕 why=over-share，
   逐出条目在账上可查。
6. **份额覆盖档（long_horizon_bugfix，tool-result .45）**：min() 与覆盖表同享语义
   （生效上限＝min(12000, .45×预算)），复跑三单 #408 看读循环留存率。
7. **task 小节**：长题面（django 系）在新口径下仍走指针卡不闷杀；短题面逐字节照旧。
8. **窗口三档**：256K／512K／1M 三档各跑一轮，验装配预算随档取值、两道闸都在该预算上求值。
9. **冷面摘要**（cold-summary）：小箱（8k 预算）下摘要节仍装得下（实测 ≈130 token ≤ 阈值 160）；
   超阈值时验「拒装留痕」而非静默丢。
10. **章程／工具定义节**（charter／tool-def）：小箱 8k 预算下生效上限压到 400／800，
    确认不会因超上限而拒装整轮。
11. **法册指纹**：改后 `kinds_version` 换指纹（预期）；`context.kinds_version` 在账上与法册全文哈希一致。
12. **门禁**：考场机上 `py/gates.py` 全量面跑一遍（本批在本地跑，见下），确认 24 道门与注册表仍对齐。
13. **法册/执法面同批同步**：考场机从仓库取法册与装配器后，单元值＝12000、装配器按 min() 求值、
    runtime 的 LONG_TEXT＝48000 三处**必须同批**到位（不同批＝版本漂，症状是「8k 工具输出又被转指针」）。

---

## 五、防漂与边界声明

- 本批只动三个件：法册 `core/law/context-kinds.toml`、执法面 `py/context_assembler.py`、
  runtime `sihruntime/context.py`；**未动** bench／judge／runner／providers。
- ~~法册与执法面在 runtime 仓 git 之外（实测路径 `/private/tmp/core/law/context-kinds.toml`、
  `/private/tmp/py/context_assembler.py`）~~——**rig 布局下已改口径**（2026-11-21 重构后）：
  三个件都在 rig 仓内（`core/law/`＋`py/`＋`runtime/`），同仓同批同 commit 落盘，见下第六节。
- 本批**未**顺手改：route-pointer 种类缺失（批⑱未签件）、法册 18 种断言、冷面 kind 数断言——
  均为法线接门批既有红，与本批无关。

---

## 六、rig 侧落地与验收（2026-11-21，rig 仓 `core/`＋`py/`＋`runtime/` 布局）

### 6.1 落地前的样子（rig 侧起点）

rig 重构后的起点里，**runtime 侧已带批⑳甲（辛 commit：LONG_TEXT＝48000、task_section 生产侧
按 min() 先转指针），考题 `runtime/tests/test_ctx_batch20_min_unit.py` 9 道已在册**，但
**法册与执法面尚未落地**：法册 `tool-result` 单元仍是 4000、头部无裁定块；装配器 `_make_card()`
按「单看单元」判超限（无 min()）。故本 rig 侧施工＝把法册＋执法面两件补齐到与 runtime 同口径。

### 6.2 改动点（rig 侧）

| 件 | 改动 |
|---|---|
| 法册 `core/law/context-kinds.toml` | `tool-result` 单元 4000→**12000**（note 同步写定标与生效口径）；头部新增**裁定块**（生效语义＝`min(unit_budget_tokens, budget_share × 本轮装配预算)`／两道闸并存取最小／份额闸管合计照旧 drop 留痕／窗口三档政策 512K·1M·256K＝引擎服务窗口非本册数值／裁定日期 2026-11-21／两份实证 RERUN92 病历 10614＋烟考四败局 13033·10554·3069·3993＋提案出处）；`[registry] schema @6→@7`、`revision → batch20-min-unit`（`calibration` 一字未动，`test_ctx_replay_check` 钉着 `uncalibrated-v1`）；新增修订记一条（并注明本册另有一条 @7＝ctx-first 实验批·未签，本条是签核裁定面；承重版本号以机器派生的 `kinds_version` 指纹为准）；其余 17 种 kind 取值一字未动，份额合计仍 1.00 |
| 执法面 `py/context_assembler.py` | 新增 `_unit_gate()`＝`min(unit, max(1, floor(budget × 有效份额)))`（份额取覆盖后的值）；`assemble()` 把 `budget`＋已解析份额传进 `_make_card()`；`_make_card()` 的 `over` 判据由「超单元」改为「超生效上限」——**超限处置一字未改**（转指针卡：原文落物件库、卡带 ref／preview、kind 不换装），「无 ref（指针指空）即拒装」与「强内联即拒装」两个出口保留，错误串带生效上限来源；**份额闸逐字未动**（cap 口径／drop 策略／逐出留痕／留痕闭集校验全部照旧）；头注 CTX-16 改写成 min() 口径（不留「头注说一套、代码做一套」）；`assemble()` docstring 与批 15 份额覆盖条同步加注 |
| runtime `runtime/sihruntime/context.py` | 已在位（辛 commit）：`LONG_TEXT＝48000`（12000×4）、`task_section()` 按 min(单元, 份额×本轮预算) 先转指针。本 rig 侧**未再改字节**——与上游 辛 commit 同批同值 |
| 考题 | `runtime/tests/test_ctx_batch20_min_unit.py` 9 道（上游 辛 commit 已带，本 rig 侧逐条跑通，见 6.3） |

### 6.3 rig 侧家族结果（实测）

| 家族 | 结果 |
|---|---|
| 新考题 `runtime/tests/test_ctx_batch20_min_unit.py` | **9/9 绿**（九道覆盖工单六问：①大箱 min 选单元 ②小箱 min 选份额、单份即转指针 ③8k 工具输出全文在场 ④份额合计超限 drop 留痕 ⑤指针卡 preview/ref/kind 回归 ⑥share_overrides 路径 min() ＋法册定标 ⑦法册头注记裁定 ⑧runtime LONG_TEXT 对齐） |
| 装配器自检 `env PYTHONPATH=py python3 py/context_assembler.py --check` | **110/110 绿**（上游 108 项＋本 rig 侧新增 2 项 min() 语义自检：份额侧更小时「无 ref 即拒装」与「有 ref 即转指针」） |
| 防漂门 `env PYTHONPATH=py:runtime python3 py/header_claims.py --check` | **绿**（8 声明 × 8 检查／3 条候办） |
| runtime ctx 家族 `test_ctx*.py`（704 题） | 基线 **6 红** → 改后 **2 红**，**新增红 0**；改后剩的 2 红＝基线同集（`test_ctx_batch82_handbook` setUpClass、`test_ctx_batch87_assets` handbook 铭牌表），属法线接门批既有红，与本批无关 |
| 门禁会话面 `py/gates.py --face session`（23 道：跳过 核签／提交门／自报／执法登记） | 本机 **11/21 绿**（「证书」「Lean」两门环境性挂起，不在本机判）；**基线同跑 11/21 绿、红门逐条同集**（自检／裁定／覆盖／视图／铁鸟／真机对表／内核对表／聊天口／真机运行时／接门——均为 rig 拷贝缺 `rust/`、`generated/` 产物与钉面件所致），本批相关的两道门「装配」「防漂」在基线与改后**均绿** |

**基线取法**：改动前的 HEAD（`22553b3`）另开一份只读 worktree（`git worktree add --detach`），
与改后逐条同口径跑同一批命令（ctx 家族／门禁会话面），逐条对红项集合。

### 6.4 rig 侧额外同步（一处旧断言随新口径改写）

`runtime/tests/test_ctx_batch65_memory.py`（批 65 记忆注入）：旧用例用「单份 memory 卡（93 token）
超份额 → 被逐出留痕」造「被挤」——新口径下该单份先撞**单元闸**（生效上限＝min(单元 2000, .01×100＝1)）
且无 ref → 拒装（整轮闷杀），故按上游同批做法拆成两题：
① 份额闸回归改到装配器层——两节 memory 各 10 token（各 ≤ 生效上限），合计 20 > cap 10 → 后一节
按 drop=lowest 逐出并留痕（why=over-share），份额闸逐字未动的证据保留；
② 新增「单份超生效上限且无 ref → 拒装（指针指空，fail-closed）」——把这次**行为变化**钉在题面上。

**留痕的已知缝（待考场机验）**：memory 注入是**单节**卡，极小装配预算下（如 100 token）它会先撞
单元闸而无 ref 可转 → 拒装；真实窗口预算（32k/512k/1M）下 memory 份额额度（320／5120／10240 token）
远大于其注入规模，不触发。生产侧若要让 memory 在极小预算下也不闷杀，须照 task_section 的做法给
它补 ref／preview 指针料——本批未做（超出工单三件范围），列入待验清单第 14 项。

### 6.5 rig 侧考场机待验清单（在上游 13 项基础上追加）

上游 13 项（病愈直证／烟考四败局／大箱 512K／小箱 32k／小箱份额闸回归／份额覆盖档／task 小节／
窗口三档／冷面摘要／章程·工具定义节／法册指纹／门禁全量面／法册·执法面·runtime 同批到位）**全部保留**，
追加：

14. **memory 注入在极小预算下**：8k 档（或更小）窗口装记忆注入时，确认不出现「无 ref 却超生效
    上限」的整轮拒装；若出现，按 6.4 的已知缝处置（生产侧补指针料），不在本批改。
15. **rig 三件同批**：从 rig 仓取 `core/law/context-kinds.toml`＋`py/context_assembler.py`＋
    `runtime/sihruntime/context.py` 后，单元值＝12000、装配器按 min() 求值、LONG_TEXT＝48000
    三处必须同批到位（症状：8k 工具输出又被转指针＝版本漂）。

