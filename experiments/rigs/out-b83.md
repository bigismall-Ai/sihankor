# 批83 完工报告（out-b83）——外层墙钟×自动续局修法＋哨兵模式＋529 退避

> **工单**：批83——外层墙钟×自动续局修法＋哨兵模式＋529 退避（SIGTERM 连环案破案后的修复批；P-200 结案件）
> **施工**：主仓（照 b62/b63/b67/b75/b78/b80/b81/b82 先例）；批前基线 HEAD `aafd359`；**考场机零动作**
> **红线**：`--no-verify` 带门禁红入仓（红形照实落台账，批前基线 27 道门红名单逐门对照）
> **一句话**：外层 `timeout` **不知道局数**——bench.cli 单次调用内引擎会**自动开续局**（transport 死／LIV-05 到点），
> 前几局烧掉大头后**续局只分到残料**，timeout 到点的 SIGTERM 落在残局头上 ⇒ 引擎写取消标记 ⇒ 账面记
> **external_cancel**（**冒充**「人显式叫停」）。本批三处修法：①**剩余预算传递**（每局生效墙钟＝
> **min(声明 wall_budget, 外层剩余)**——取小不取大，零新闭集值）；②**park 代必死局**（外层剩余 < 起步量 ⇒
> **不开新局**，改走既有 `park=queued`，零新机制）；③**external_cancel 收口接 best**（SIGTERM 落下时取消前的
> best 快照**走判卷**——不是空账；死因**细分**出 `wrapper_timeout`，不再冒充 external_cancel）。
> 另两件在 driver 层：transport 死**退避重排**（60s×波次，基数住法册）＋哨兵 `EXAM_PAT` 对不上现役命令行
> 的**报告与建议文案**（哨兵本体**零改动**，候用户裁）。

---

## 一、交付物（十二件；**入仓 11 件** ＋ 回执 1 件只落工作树）

| # | 件 | 落点 | 性质 |
|---|---|---|---|
| 1 | 法册：探活册新增 `[outer_wall]`（续局最低起步量 600s／外层预算缺省）＋`[transport_backoff]`（退避基数 60s）＋`[cancel]` 扩两键（取消载荷／SIGTERM 载荷） | `core/law/liveness-policy.toml`（改，＋106） | **法源·法册数据件** |
| 2 | 读册器：取消**来源**可辨（`cancel_source()`／两载荷读写）＋外层墙钟段与退避基数读册器（缺段＝闸休眠） | `runtime/sihruntime/liveness.py`（改，＋118） | 判据面 |
| 3 | 跑批层：外层剩余预算 **min** 传递＋**续局预算闸**（park 代必死局）＋**SIGTERM→wrapper_timeout 收 best 走判卷**＋**传输死退避重排** | `runtime/bench/runner.py`（改，＋301/−13） | 执法面·跑批层 |
| 4 | 册子：成绩账死因闭集**加一值** `wrapper_timeout`（登记）＋`[run].outer_wall_budget_s`／`[run].transport_backoff_enabled`（跑批调用面输入） | `runtime/bench/bank.toml`（改，＋45/−2） | **登记册·数据件** |
| 5 | **册子装载面**：补进 `[run]` 白名单两键（`outer_wall_budget_s`／`transport_backoff_enabled`）——**未知键此前被丢弃**（宣称的接线原本悬空） | `runtime/bench/bank.py`（改，＋17） | 执法面·跑批层 |
| 6 | CLI：旗 `--outer-wall-budget`（外层 `timeout` 的秒数） | `runtime/bench/cli.py`（改，＋9/−1） | 命令面 |
| 7 | 考题 **26 例**（1427 三局剧本重放／external_cancel 接 best／wrapper_timeout 在场／退避三态／零回归／法册面） | `runtime/tests/test_b83_outer_wall.py`（**新**，约 860 行） | 闸可杀 |
| 8 | 前批考题连带更新（工单授权的语义变更：死因闭集加一位） | `runtime/tests/test_b46_closure.py`（改，＋10/−6） | 考题 |
| 9 | 前批考题连带更新（同上；该件曾因此变红，已修） | `runtime/tests/test_b82_directive_persistence.py`（改，＋9/−3） | 考题 |
| 10 | 跑批脚本两小件（driver 层）：①退避重排已落地 ＋ 跑批脚本接线建议；②哨兵 `EXAM_PAT` **报告与建议文案**（哨兵本体零改动） | `experiments/rigs/out-b83-driver.md`（**新**） | 报告·建议文案 |
| 11 | 派生面随批重渲：手册投影（死因闭集加一位）＋**执法登记候选面**（机械重渲，1 行） | `docs/HANDBOOK.md`（改，＋2/−2）／`generated/model/enforcement-candidates.tsv`（改，1 行） | 生成物·**随渲重产** |
| 12 | 完工回执 | `DONE-B83.txt`（**新**·**只落工作树·不入 git**，照先例） | 回执 |

**零面**：**零公式入册**（登记册新公式 **0 条**）、**零新增 CLI 命令**（只加旗，不加命令）、
零新增账本事件型、零 LLM 判卷、**判卷五类闭集其余零动**、**成绩账字段闭集零扩**、
**AGENTS.md 零改动**、**引擎 `runtime/sihruntime/engine.py` 零改动**（本批只碰法册＋读册器＋跑批层）。

---

## 二、病根与修法（法源面）

### 2.1 病根（主编排 2026-11-30 破案，四案全对上）

- bench.cli **单次调用内**引擎对两件事**自动开续局**：① transport 死（如 MiniMax **529 过载**）；② **LIV-05** 墙钟到点。
- 外层 `timeout 8100` **不知道局数**：前几局烧掉大头后，**续局只分到残料** ⇒ timeout 到点的 SIGTERM 落在它头上
  ⇒ 引擎写取消标记 ⇒ 账面记 **external_cancel**（**冒充**「人显式叫停」）。
- 四案：**1702**（3 局）、**5317**（7278+829s）、**1252**（smoke3）、**1427**（smoke5：4542+2681+881s，**第 1 局即 529 过载**）。

### 2.2 三处修法（**跑批层**；引擎只问「要不要交卷」，零新语义）

| 修法 | 判据 | 落点 | 闭集 |
|---|---|---|---|
| ① **剩余预算传递** | 本局生效墙钟 ＝ **min(声明 wall_budget 剩余, 外层剩余)**——**取小不取大** | `runner.py: run_real_iterative`（`_effective_wall_budget_s`） | **零新闭集值**（沿用 LIV-05 强制交卷通路） |
| ② **park 代必死局** | 外层剩余 **< 续局最低起步量**（法册 600s，未校准 v1）⇒ **不开新局** | 局内 park 闸 ＋ 迭代档预算闸（两处同一把尺） | **零新机制**（既有 `park=queued`＋批61 的 assembler 遗产继承路） |
| ③ **external_cancel 收口接 best** | SIGTERM 落下 ⇒ 取消前 best 快照**走判卷**（照 LIV-05／CONV-03 同款）；死因**细分** `wrapper_timeout` | `runner.py: _run_real_inner`（`wrapper_cut` 分支）＋`liveness.py` 取消来源可辨 | **死因闭集加一值**（`wrapper_timeout`；登记在册子 `[run].abort_kinds` 末尾，既有七值一字不动） |

### 2.3 法册新段（**政策族出生证明**；数值住法册，码里零字面量）

| 段／键 | 值 | 判据含义 | 来历 |
|---|---|---|---|
| `[outer_wall].min_start_s` | **600** | 续局**最低起步量**：外层剩余 < 它 ⇒ 不开新局（park 代必死局） | **同源取法**：与每题墙钟预算量级同（小时级）——一局至少要有 10 分钟才可能跑完「读码→改→跑测」的最小循环；**未校准 v1**（校准面＝多题「每局实际耗时 P10」） |
| `[outer_wall].outer_budget_s` | 0 | 外层预算**缺省**（0＝不设） | 调用面输入（CLI 旗／册子键覆盖），**不是判据** |
| `[transport_backoff].base_s` | **60** | 传输死退避基数：第 N 波退避 ＝ **基数 × N** 秒 | **同源取法**：过载（529）通常是分钟级退潮，一分钟足以让端点恢复；**未校准 v1**（校准面＝「529 恢复时长」分布账） |
| `[cancel].cancel_payload` | `cancel requested` | 显式取消的标记载荷 | 协议文本（写读对表用） |
| `[cancel].sigterm_payload` | `sigterm` | SIGTERM 的标记载荷——**与显式取消可辨** | 同上 |

**分家口径（法册 vs 跑批册）**：法册管「**等多久是对的**」（判据：基数 60s）；
跑批册管「**这一跑等不等**」（运行决策：`[run].transport_backoff_enabled`）。
**启用面不住法册**——它是运行开关，缺省关＝旧路径逐字节不变（详见 §六·5）。

---

## 三、件2-3：读册器与跑批层（执法面）

### 3.1 取消**来源**可辨（载荷判据住法册）

- `install_cancel_signal_handler`（SIGTERM handler）落的载荷从 `"cancel requested"` 改成法册现读的
  **`sigterm_payload`**（`"sigterm"`）——**同一路径语义**（取消标记），但**载荷可辨**。
- `liveness.cancel_source()` 现读标记内容判来源：SIGTERM 载荷 ⇒ `sigterm`；其余（含读不出／形状不认识）
  ⇒ `cancel`（**保守默认＝旧语义**，不静默把显式取消升级成 wrapper_timeout）。
- 显式取消（人写标记）写 `cancel_payload`（`"cancel requested"`）——**与批㊷ 逐字节同**。

### 3.2 跑批层三处接线

1. **剩余预算传递**：`run_real_iterative` 算 `outer_deadline`；每次开新局前
   `effective = _effective_wall_budget_s(wall_deadline, outer_deadline)`＝**min**（0＝不设者不参与取小）
   传给该局的 `wall_budget_s`；同时把**外层剩余**作为 `outer_wall_budget_s` 传下去。
   **外层预算没配 ⇒ 全段闸门休眠 ⇒ 旧路径逐字节不变**。
2. **park 代必死局**：
   - **局内**（`_run_real_inner`）：收卷时按**外层剩余**（该局起算）判——剩余 < 起步量 ⇒
     **入 park 待续队列**（遗产＝F 轨迹＋best 指针＋探查结论，照批61 的 `build_park_legacy`）
     ＋ 理由点名「**不开新局**」；
   - **迭代档**：局返回后、开下一局前，用**同一把尺**（局报的 `outer_left_s` 优先）判——不足则
     **不再开新局**（回执 `park_stop=true`，理由写明「那一局注定被外层掐掉＝空账＝白烧」）。
   - 三条前提（缺一即不 park，照旧）：外层预算**有值**／本局**没过**／判卷环境**不坏**（路径 C）。
3. **external_cancel 收口接 best**：SIGTERM ⇒ `wrapper_cut=true` ⇒ **不走 abort 分支**，改走
   **强制交卷同款收卷**（收 best 快照 → 走判卷 → 出 judged 终态）；死因落 `wrapper_timeout`
   （判卷死因另有其人时照旧优先——既有语义不动）；收卷方式归既有 **`forced_submit`** 类（**不新增闭集值**）。

### 3.3 传输死退避重排（driver 层，引擎零改动）

- 迭代档的传输死**重开分支**：重开前退避 ＝ **基数 × 波次**（法册 60s×N，线性加码；
  上限由既有 `transport_retry_max` 收口）。
- 退避**分段睡**（1s 一段）：每段查取消标记与外层期限——外层 `timeout` 到点**立刻收手**。
- **启用面在跑批册**（`[run].transport_backoff_enabled`）：**缺省关**⇒零间隔重开＝
  批⑦ 旧行为逐字节不变；**生产跑批册显式开闸 true**⇒生产照旧受 529 退避保护。
- 基数 0 ＝ 关（开着闸也等 0 秒＝旧行为）。

---

## 四、件4-5：册子登记、装载面与旗链

- **死因闭集登记**：`[run].abort_kinds` 末尾追加 `"wrapper_timeout"`——**既有七个值一字不动、顺序不动**；
  册内注释同步写明扩位出处（SIGTERM 连环案）与「pass 行带 wrapper_timeout」这一**唯一例外**
  （那一行本就不是好收场——局被外层掐断了；判卷真值在 verdict 列，掐断死因在 abort_kind 列，两轴分开记）。
- **`[run].outer_wall_budget_s`** ＝ 外层 `timeout` 的秒数（跑批调用面**输入**，不是判据）；0＝不设。
- **`[run].transport_backoff_enabled`** ＝ 退避启用面（跑批调用面的**运行决策**，不是判据）；
  缺省 false＝关；**生产册开闸 true**。
- **装载面补正（`runtime/bench/bank.py`）**：册子 `[run]` 段的键**不是**原样透传——
  `_load_run` 按**白名单**装载，**未知键丢弃** ⇒ 本批新增的两键若不补进白名单就**到不了
  跑批层**（宣称的「缺省取册子」是**悬空的**）。本批把两键补进白名单（缺省值与形状
  照 `wall_budget_s`／`freeze_split` 同款 fail-closed：负数／非整数／非布尔＝拒载）。
- **旗链**：`sih bench run <id> --outer-wall-budget 8100` → `run_real_iterative(outer_wall_budget_s=…)`。

---

## 五、考题（26 例，`runtime/tests/test_b83_outer_wall.py`）

| 面 | 考题 | 断言要点 |
|---|---|---|
| 法册 | `test_01`–`test_06` | `[outer_wall]`／`[transport_backoff]` 在册；读册器现读（600／60）；死因闭集**只加一位**；**判卷五类闭集零动**；**生产跑批册显式开退避闸**（接线在位，不悬空）＋缺省关 |
| 取消来源 | `test_10`–`test_12` | 显式取消载荷＝`cancel requested`；SIGTERM 载荷**不同字**；**真信号面**（子进程收 SIGTERM ⇒ 标记落 `sigterm`） |
| **1427 三局剧本重放** | `test_20`–`test_23` | ①第 1 局 transport 死 ⇒ **第 2 局实际墙钟＝外层剩余**（`seen` 旗链读数：全量 → 剩余）；②第 2 局 **LIV-05 到点**（`rule=LIV-05`，墙钟秒数 < 外层全量）；③**第三局没开**（2 行成绩）＋ **park 在案**（队列有行＋理由「不开新局」）＋回执 `park_stop`；④**零 external_cancel** |
| 负例 | `test_24` | 没配外层预算 ⇒ 局预算照旧（0）、无 `park_stop`、预算闸不触发 |
| **external_cancel 接 best** | `test_30`–`test_34` | 被掐局**走判卷**（verdict ≠ aborted）＋**非空 diff**（补丁没丢）＋`abort_kind=wrapper_timeout`＋收卷方式归 `forced_submit`；**显式取消旧语义不变**（仍 `external_cancel` ＋ aborted）；best 收卷面接真 best |
| 退避 | `test_40`–`test_42` | 开闸＋基数 2 ⇒ 两波退避请求＝`[2, 4]`（基数 2×波次）＋真睡 6s；**负例①**：跑批册**缺省无开关**⇒零退避；**负例②**：基数 0⇒零退避 |
| 零回归 | `test_50`–`test_53` | 干跑档无新字段／无 park；单局无 `outer_left_s`／无 `park_stop`；**判卷零 LLM**（判卷器不碰模型面）；CLI 旗链接到迭代档 |

**缩比说明**：1427 剧本按比例缩（外层 9s／起步量 3s／第 1 局死前烧 0.5s）——**形状同构**，
比例相同；断言全部写成**形状断言**（剩余 < 全量、局数、park、零 external_cancel），不钉绝对秒数。

### 5.1 三局剧本重放的**实测读数**（缩比版：外层 9s／起步量 3s／第 1 局死前烧 0.5s）

| 读数面 | 实测值 | 判读 |
|---|---|---|
| 各局**实收**墙钟 | **[8, 5]** 秒 | 第 1 局吃外层预算（8 ≤ 9）→ 第 2 局拿的是**剩余**（5 < 8）⇒ **剩余预算传递生效**（取小不取大） |
| 成绩行数 | **2** 行 | **第三局没开** ✔ |
| park 待续队列 | **2** 行（均带遗产 `best_n／best_ref／conclusions／f_traj／from_sid／window`） | 两局都进了既有 park 面；**代必死局不重复入队**（已 park 则不重入） |
| 回执 `park_stop` | **true**（`outer_left_s=0`） | 迭代档**不再开新局** ✔ |
| 回执理由 | 「外层墙钟剩余 **0** 秒 < 续局起步量 **3** 秒——**不开新局**（那一局注定被外层掐掉＝空账＝白烧）；park 代必死局（待续队列在案，重开走 assembler 继承上轮遗产）」 | 理由**点名**不开新局 ✔ |
| 成绩行死因 | 第 1 局：transport 死（reason 带「传输重试1:」前缀）→ 第 2 局：**rule=LIV-05 到点强制交卷**（墙钟 5 秒） | 两局 `abort_kind=null`（**都不是 external_cancel**） |
| 全账 `external_cancel` 行 | **0** | **零 external_cancel** ✔（病根口径） |

---

## 六、验证读数（pyenv 3.14.4）

### 6.1 新考题

- `runtime/tests/test_b83_outer_wall.py`：**26 例全绿**（83.61 秒）。

### 6.2 全量 runtime 套件（回归面）

- **跑法**：**分件跑法**（199 件，每件独立进程＋300s 超时）——单次全量跑会卡死
  （既有 chat／ONNX 桥管道死锁，非本批引入；批82 同样记载）。
- **本批树读数**：`passed=2917｜failed=21｜error=11｜skipped=31｜**hung=0**`（199 件）。

| 红件类型 | 件 | 判读 |
|---|---|---|
| 失败型（9 件） | `batch5_expand` 1f／`batch6_dump` 3f／`batch81_capability` 3f／`enforcement_registry` 1f／`intent_b3` 3f／`intent_b4` 5f／`live3_wrapup` 1f／`selfhost_bridge` 3f／`ctx_batch21_test_evidence_ws` 1e | **基线树 `aafd359` 同跑法逐件同数**（见下表）⇒ 预存在 |
| 环境型（1 件） | `seat_parity` 1f（`'minimax' 钥匙环境变量名两本账不同名`） | **机器本地 `.sih/keys.toml`** 造成（该件在干净 worktree 里绿；把**同一份** `.sih` 放进基线树 → **基线树同数同红**）⇒ 预存在，本批零关系（本批不碰接入件／providers） |
| 收集错误型（10 件） | `bench_intent_seat`／`ctx_batch11_retry`／`ctx_batch12_profiles`／`ctx_batch12_tool_alias`／`ctx_batch13_providers`／`ctx_batch17_locator_render`／`fuzzy_replace`／`fuzzy_wire`／`provider_transport_retry`／`provider_wire_formats` | **分件跑法的瞬态收集错误**：单独复跑**本批树 10/10 全绿**、**基线树 10/10 全绿**；本批「修前／修后」两次分件跑法**同形同数**（11 error 两次都在）⇒ 与本批零关系 |

- **基线树对照**（`/tmp/b83-base` worktree ＠ `aafd359`，同跑法、同机器、机器空闲）：
  **9 件红，逐件同数**（上表失败型 9 件）——**零新增红**。
- **修前／修后同树对照**（同一棵本批树，分件跑法跑两遍）：
  **新增红 ＝ 0**；修后**转绿 4 件**（`test_b82_directive_persistence` 闭集钉修好 ＋
  `test_bench_runner_transport`／`test_bench_batch21_transport_p2p`／`test_bench_batch23_transport_r1r6`
  三件传输考题**挂死转绿**——见 §6.5）；**其余红件逐件同数**。

### 6.3 门禁 27 道（与批前基线逐门同形）

| 树 | 读数 | 红门 |
|---|---|---|
| **本批树** | **23/27 绿** | 核签／提交门／聊天口／执法登记 |
| 批前基线 `aafd359`（批82 报告读数） | **23/27 绿** | **逐门同名**（核签／提交门／聊天口／执法登记） |

- 本批树总判：`{"tool": "gates", "status": "reject", "detail": {"failed": ["核签", "提交门", "聊天口", "执法登记"]}}`
  ⇒ **零新增红**。
- 三门逐字同形：核签 `fixtures 96/98`（本批未动 sha 绑定资产）／提交门「钩子实跑红：45f5561
  失效，须重产重签」／聊天口 115 checks。
- **执法登记**：红名同形，**红因较基线少一条**——本批按「生成物随渲重产」纪律用官方通道
  机械重渲了候选面（`py/enforcement_registry.py scan`）⇒「候选面被手改」这条**消失**；
  余下唯一红因＝「门禁台账过旧：最新行 dirty=true（跑门时工作区有未提交改动）——提交后重跑」
  ⇒ **随提交自愈**（见 §八·收工后复跑读数）。
  （候选面那 1 行漂移＝**批82 遗留**：基线 `5f48db5` 干净树 0 漂移、`aafd359` 1 行漂移；
  本批自己的编辑对该面**零贡献**——本批树与基线树现算差**逐行相同**。）
- **提交后复跑读数（收工读数）**：仍是 **23/27 绿、红 4 逐门同名**；执法登记的红因
  **再少一条**——「台账过旧（dirty=true／commit≠HEAD）」随提交**自愈**，余下唯一红因＝
  **三查②**：「语义钉所指门『提交门』在台账最新行为 reject」⇒ 那是**预存在红门**
  （提交门自基线起就红），钉面如实不绿——与本批无关（照批78 同一形态）。

### 6.4 其它红线自查

- **AGENTS.md 零改动** ✔（官方通道 `py/guide.py --agents` 重渲后**零 diff**）。
- **考场机零动作** ✔（本批一件不碰跑批面／题库／哨兵）。
- **零公式入册** ✔（登记册新公式 0 条）。
- **零新增 CLI 命令** ✔（只加旗）。
- **判卷零 LLM** ✔（判卷器只跑命令；考题全 mock 端口）。
- **引擎零改动** ✔（`runtime/sihruntime/engine.py` 未入 diff）。

### 6.5 **一处自曝并修掉的回归**（退避默认开 ⇒ 前批 3 件传输考题挂死）

第一版把退避**默认开**（法册 60s 直接生效）⇒ 任何走「传输死→重开」路径的跑批都
真睡 60s×波次。前批 3 件传输考题因此**每件多睡 180s**，全量回归里**挂死**（>300s 被杀）。

| 树／配置 | `test_bench_runner_transport` | `test_bench_batch21_transport_p2p` | `test_bench_batch23_transport_r1r6` |
|---|---|---|---|
| 基线树 `aafd359`（同跑法） | 15 passed **9.96s** | 20 passed **1.86s** | 18 passed **0.16s** |
| 本批树·退避默认开（第一版） | **>300s 挂死** | **>300s 挂死** | **>300s 挂死** |
| 本批树·退避基数钉 0 | 15 passed **20.6s** | 20 passed **3.7s** | 18 passed **0.2s** |
| **本批树·修后（启用面挪到跑批册）** | 15 passed **26.54s** | 20 passed **4.81s** | 18 passed **0.27s** |

- **修法不是「改考题迁就实现」**：把**启用面**从「默认开」挪到**跑批册显式开闸**
  （`[run].transport_backoff_enabled`，**缺省关**）——法册仍管「等多久是对的」（60s），
  跑批册管「这一跑等不等」。前批考题用的迷你册**无此键** ⇒ 旧路径逐字节不变；
  **生产跑批册开闸 true** ⇒ 生产照旧受 529 退避保护。
- **前批 3 件考题一字未改**（只改了跑批层与册子）。
- **顺带补正**：`_load_run` 按白名单装载 `[run]` 键（未知键丢弃）⇒
  `[run].outer_wall_budget_s` 此前**从未**到达跑批层（法册与 CLI 帮助宣称的
  「缺省取册子」原本**悬空**）——本批补进白名单，宣称即在位。

---

## 七、遗留与候裁（不代裁）

1. **哨兵 `EXAM_PAT`**：`"bench run"` 对现役命令行（`bench.cli … run …`）不匹配＝**对跑批全盲**。
   本批**只交报告与建议文案**（建议 `bench\.cli`；GPU-idle 规则注明**仅适用本地模型通道**）——
   **哨兵本体零改动**（哨兵系 2026-11-16 用户令件），**候用户裁**。
2. **跑批脚本接线**：`--outer-wall-budget` 须与外层 `timeout` **同源**（同一个变量）——
   建议文案在 `out-b83-driver.md`；**考场机零动作**，候用户裁后落。
3. **两个未校准 v1 数值**：`min_start_s=600`（续局最低起步量）、`base_s=60`（退避基数）——
   校准面已写进法册头注（多题「每局实际耗时 P10」／「529 恢复时长」分布账），**待实测派生**。
4. **`pass 行带 wrapper_timeout`**：本批**唯一**打破「pass 行 abort_kind 恒 null」不变量的一处
   （已写进册子注释：那一行本就不是好收场）。若人裁「要保不变量」，改法＝pass 行落 null、
   掐断死因只进 reason（**一行可改**）。

---

## 八、报告送达 ＋ 收工回执

- 本报告：`experiments/rigs/out-b83.md`；driver 两小件：`experiments/rigs/out-b83-driver.md`；
  完工回执：`DONE-B83.txt`（按先例**只落工作树·不入 git**）。
- **新 HEAD `ea47a87`**（批前基线 `aafd359`；提交 **11 件**：`core/law/liveness-policy.toml`／
  `runtime/sihruntime/liveness.py`／`runtime/bench/runner.py`／`runtime/bench/cli.py`／
  `runtime/bench/bank.toml`／`runtime/bench/bank.py`／`runtime/tests/test_b83_outer_wall.py`（新）／
  `runtime/tests/test_b46_closure.py`／`runtime/tests/test_b82_directive_persistence.py`／
  `docs/HANDBOOK.md`／`generated/model/enforcement-candidates.tsv`；`--no-verify`，
  **跑门行不入提交**，`core/law/gate-ledger.ndjson` 未入提交——照 b50-62 先例）。
- **新考题数**：**26 例**（`runtime/tests/test_b83_outer_wall.py`，新件，全绿）。
- **零新增红**：全量 runtime 套件（分件跑法）红件与基线 `aafd359` **逐件同数**；
  27 道门 **23/27 绿、红 4 逐门同名**；`AGENTS.md` 官方通道重渲**零 diff**。
- **三局剧本重放读数**：各局实收墙钟 **[8, 5]**（第 2 局吃外层剩余）｜成绩行 **2** 行｜
  park 队列 **2** 行（带遗产）｜回执 `park_stop=true`、`outer_left_s=0`｜理由点名「**不开新局**」｜
  两局 `abort_kind=null`｜全账 **external_cancel 0 行** ⇒ **第三局 park，没开第三局**。
- **回执一句话**：新 HEAD `ea47a87` ＋ 新考题 **26** 例 ＋ **零新增红**（门 23/27、红 4 逐门同名；
  套件红件与基线逐件同数）＋ 三局剧本重放**第三局 park**（park_stop=true、零 external_cancel）。
