# 批78 完工报告（out-b78）——进步镜（诚实的镜子）＋冷热按相反转＋假绿护栏

> **工单**：批78——进步镜＋盲区①治理（用户方向盘 2026-11-29：「每步是否有进步的正途＝上下文装配当诚实的镜子」＋「冷热按相反转」）
> **施工**：主仓（照 b62/b63/b67/b75 先例）；批前基线 HEAD `e3937a8`；**考场机零动作**（验收后另单同步——本批一件不碰跑批面）
> **红线**：`--no-verify` 带门禁红入仓（红形照实落台账，批前基线 22/27 红名单逐门对照）
> **一句话**：上下文里立第 21 种「进步镜」——每轮把会话账如实折成五块（**0 次跑测就写 0 次跑测**）端给模型，冷热按「相」对转，判官路径整体撤除；best 快照加一道假绿护栏（改过测试跑出来的绿不作参选依据）。

---

## 一、交付物（十四件入仓）

| # | 件 | 落点 | 性质 |
|---|---|---|---|
| 1 | 法册：第 21 种 `progress-mirror` ＋ `[progress_mirror]` 段（相判定／冷热对转／land_tools） | `core/law/context-kinds.toml`（@10，改，＋90 行） | **法源·随批重渲** |
| 2 | 装载即验（缺段／缺键／越型／两相步集重叠 ⇒ 整册拒载） | `py/context_assembler.py`（改，＋51 行） | 判据面 |
| 3 | 镜面纯函数件（相判定＋五块折叠＋人话折叠） | `runtime/sihruntime/mirror.py`（**新**，409 行） | 零 LLM·无 CLI |
| 4 | 装配段（CTX-20 凭据／CTX-10 自报／冷块落物件库） | `runtime/sihruntime/context.py`（改，＋61 行） | 装配面 |
| 5 | 引擎面（账本现算镜面事实＋相判定＋预算镜像＋假绿护栏接线） | `runtime/sihruntime/engine.py`（改，＋184 行） | 执法面 |
| 6 | 护栏面（触碰文件解析／验证目标映射／候选带标记／参选过滤） | `runtime/sihruntime/convergence.py`（改，＋77 行） | 护栏面 |
| 7 | 渲染去向登记（新 kind 的第三道登记位——见 §四） | `runtime/agents/render_policy.toml`（改，＋8 行） | **政策件·法源** |
| 8 | 资产声明随已批改动更新（照批68／b58 先例） | `core/law/assets.toml`（改，A5 行） | **法源·明示偏离** |
| 9 | 考题 **31 例**（工单五条考题落齐＋法册面＋零回归面＋端到端） | `runtime/tests/test_b78_progress_mirror.py`（**新**，824 行） | 闸可杀 |
| 10 | 渲染版本戳换版（判据面变⇒版本变，正文不变） | `runtime/tests/test_ctx_batch29_toolspecs.py`（改，＋2 行注释） | 随判据面改 |
| 11 | 随册现数改两处既有考题（kind 20→21；intent-history .04→.01） | `runtime/tests/test_ctx_cold_hot.py`、`runtime/tests/test_b61_park.py` | 随册改 |
| 附1 | 执法登记候选面**机械重渲**（8 行） | `generated/model/enforcement-candidates.tsv` | 生成物·官方通道重渲 |
| 附2 | 运行时手册**机械重渲**（3 行：inputs_sha＋槽位行＋A5 行） | `docs/HANDBOOK.md` | 生成物·`sih handbook` 重渲 |
| 附3 | AGENTS.md **零 diff**（重渲后逐字节同） | `AGENTS.md` | 生成物·红线守住 |

**零面**：**零公式入册**（登记册新公式 0 条 ≤2，见 §七明示取舍）、零新增 CLI、零新增闭集值、零新增事件型、零 LLM 判卷、**五类闭集／budget／abort_kind 零动**。

---

## 二、件1：进步镜（法册 `context-kinds@10`）

### 2.1 立户（第 21 种）

`progress-mirror`：`source=会话账现算`／`loading=derived`／`trust=trusted`／`budget_share=0.05`／
`drop=lowest`／`verify=declared`／`unit_budget_tokens=1200`／`pointer_preview_tokens=300`／`count_cap=1`。

- **derived**＝不常驻、不靠检索命中，凭 `derivation`（`artifact:<sha16>.json`）现算；**无凭据不出节**（CTX-20）。
- **trusted**＝全部机械折叠自我方账本（判卷零 LLM）。
- **count_cap 1**＝一轮只装一份镜面；**drop=lowest**＝挤不下时它先走，不抢既有小节。

### 2.2 份额腾挪（全书合计仍 1.00，长效档覆盖后仍 1.00）

| kind | 批前 | 批后 | 说明 |
|---|---|---|---|
| `progress-mirror` | — | **.05** | 新立 |
| `intent` | .02 | .01 | 让渡方（**零现网生产者**） |
| `handoff-shared` | .02 | .01 | 让渡方（**零现网生产者**） |
| `intent-history` | .04 | .01 | 让渡方（**零现网生产者**） |
| `task`／`tool-result`／`verify-result`／`history` | — | 零动 | 承重方 |
| `snippet`／`progress-doc` | .07／.05 | **零动** | 长效档覆盖种（动其基值会破「覆盖后合计 1.00」） |

让渡口径照 @5／@8 先例但更严一格：**既零现网生产者**（runtime 装配面从不发这三种 kind ⇒ 现网装配字节零漂移），
**又不在长效档覆盖表内**（`runtime/agents/ctx-profiles.toml` 六键：tool-result／repo-map／snippet／skill／tool-def／progress-doc）
⇒ **`ctx-profiles.toml` 零改**，覆盖表仍合计 1.00。

### 2.3 相判定段（`[progress_mirror]`，CONV-07）

```toml
phase_fix_steps = ["apply", "verify", "commit"]
phase_explore_steps = ["investigate", "intent_decompose"]
land_tools = ["write_file", "edit_file", "apply_patch"]
traj_tail = 8
attempt_cap = 8
repeat_cap = 8
```

```
phase(s) = construct ⟺ (step(s) ∈ phase_fix_steps) ∨ (landed_edits(s) ≠ ∅)
phase(s) = explore   ⟺ ¬construct
```

- **零新阈值常数**：步集＝既有计划步 id 闭集（`runtime/agents/plan.toml`；`preflight` 是**角色**不是步 id，故不在册）；
  `landed_edits`＝账上落地事实（落地与否由账上结果判，**不采信模型自述**）；落地工具名闭集住法册 `land_tools`（代码零私设工具名）。
- 三个数是**显示条数上限**（形制，非判据阈值）；相判定本身零阈值。
- **冷热对转**（同一物证两相身份相反）：探查相＝轨迹与发现热／施工史与失败细节冷；施工相＝当前补丁态＋F 目标＋
  探查结论浓缩版＋失败尝试结论级一句话热／原始轨迹与失败细节冷。重复证据与预算镜像两相皆热。
- **冷面**＝本相不进热面的块，落会话物件库（卡带 ref 可取回），**零新增事件型**、零新增 dropped_why／reason_code。

---

## 三、件2：五块镜面（`runtime/sihruntime/mirror.py`，纯函数零 LLM）

| 块 | 内容 | 治的病 |
|---|---|---|
| F 现状 | 当前失败测试集；**0 次跑测如实标「0 次跑测」**（不许把没跑写成全绿） | **1031** |
| \|F\| 轨迹尾 | 逐条跑测观测（面／n／指纹／F 集），尾 `traj_tail` 行 | 缠斗看不见 |
| 独立尝试清单 | 已落地 distinct edit 概要＋各自对 F 的影响（「动了 X，F 不变」一句话级）；未落地的提案带「未落地（提案未应用）」标记 | 空转 |
| 重复证据 | 本轮提议 vs 历史提议（完全重复／同文件重复）＋**同一失败面重复跑测**（\|F\| 恒定的缠斗证据） | **905** |
| 预算镜像 | 模型调用数／token 已耗／墙钟已耗（机械事实照实端上，缺项不端） | 超支盲区 |

- F 求值**走 CONV 册同一份求值器** `convergence.observe`（零第二事实面）；工具结果从会话状态面取（`st["history"]`），**不重读物件库**（免 O(n²) 读盘）。
- 墙钟取盘上事实（会话目录创建时刻）；**读不出＝不端 0**（「已耗 0 秒」是谎话）。
- 零事实时（开局第一轮：零跑测、零编辑、零提案、零调用）⇒ **不出节**（空镜面不占预算，也不改现网装配字节）。

---

## 四、施工途中实测发现：**新 kind 的第三道登记位**（渲染去向——装配与渲染之间的失败关闭洞）

批 17 的 locator、批 67 的 memory 都是同一类病：**装配单上有、账本里有、模型从没见过**。批 68 立了
`runtime/agents/render_policy.toml`（kind→槽的去向表），表里没声明的 kind ⇒ **渲染失败关闭**
（`providers.RenderError`）。本批立第 21 种 kind，若只改法册＋装配面，镜面会**装出来但送不到模型面前**。

实测（不是推测）：首轮装配（零事实、无镜面）正常；**第二轮装配带上镜面 ⇒ 渲染失败关闭 ⇒ 会话判红**：

```
model.failed: kind='progress-mirror' 未在 render_policy.toml 声明去向（失败关闭：
  装配单上的小节不许静默丢；请先在政策件里定 system／user／user_prefix／history／channel）
task.failed: 模型调用失败：kind='progress-mirror' 未在 render_policy.toml 声明去向…
```

连带打红三件既有考题（**本批引入，当场修**）：`test_ctx_batch2b`（2 件：每条装配要配对 body 账／
删一条 model.rendered 要红）、`test_ctx_body_hash`（1 件）、`test_ctx_batch29_toolspecs`（1 件：渲染版本戳换版）。

**处置三处（各按既有先例）**：

1. `runtime/agents/render_policy.toml` 加槽位：`progress-mirror` → **system／order 55**
   （trusted 事实面照 `cold-summary` 同款口径——它是事实，不是规矩；正文自带【进步镜·本相＝…】与劝诫句，表头不重复标）。
2. `core/law/assets.toml` A5（整件 sha 绑定的渲染政策件）**随已批改动更新**——照 A5 basis 里写明的
   b58 先例（「声明已随新文件对账，照批 68 先例」）；**签核包与签名仍待人重产重签**（核签门照旧红，形态不变）。
3. `docs/HANDBOOK.md` 随批**机械重渲**（`sih handbook`：inputs_sha＋槽位行＋A5 行共 3 行）——照批53–57 每批先例。

**渲染版本戳换版**：`runtime/tests/test_ctx_batch29_toolspecs.py` 的 `GOLDEN_RENDERER_VERSION` 随判据面换版
（`80c0e21f6a60bf83` → `df2422735d76a307`）——件内体例明写：渲染判据面变则版本戳必变，
**正文哈希逐字节不变**（固定请求不带 `blocks`）；照件内先例加注释说明。

---

## 五、件3：假绿护栏（批61 护栏面顺手扩）

- 判据面＝**验证目标测试文件集**（两源并集，均机械）：① 卷面显式注入的验证目标（`Engine.create(verify_targets=…)` 随开档冻结进 `session.opened.verify_target_files`，**考场机接线候同步批——本批考场机零动作**）；② 本会话**观测到的失败测试**所属文件（账本现算）。
- 判定＝diff 文本解析出的**触碰文件集 ∩ 验证目标文件集** 非空 ⇒ 该候选带 `guarded_test_touched` 标记
  （形与批61 的 `has_run_tests_evidence` 同款：候选留档可查，参选时过滤）⇒ `select_best` **不选它**。
- 假绿候选**不占新低标杆**（不合格的证据不设门槛）。
- 映射口径（`target_files`）：`tests/test_utils.py::test_x` → `tests/test_utils.py`；纯路径 id → 自身；**裸函数名不猜**（映射不出就不算触碰）。
- 解析口径（`touched_files`）：认 `diff --git a/<p> b/<p>`（取 b/ 侧）与 `+++ b/<p>`；`/dev/null` 跳过。

---

## 六、考题（`runtime/tests/test_b78_progress_mirror.py`，**31 例全绿**）

| 工单考题条 | 例 | 断的是什么（闸可杀） |
|---|---|---|
| ① **1031 重放** | `test_20_1031_replay_zero_run_tests_honest` | 200 轮 0 次跑测＋turn 10 未落地的补丁 ⇒ 上下文里出现「**0 次跑测**」如实标注（**非全绿冒充**） |
| ② **相反转两例** | `test_22_phase_inversion_assembly_readings` | 探查相：轨迹行在热面、施工史**不在**热面正文；施工相：当前补丁态热、「跑测史（浓缩）」热、**原始轨迹不在**热面 |
| ③ **905 重放** | `test_21_905_replay_repeat_evidence_in_mirror` | 766 轮缠斗 ⇒ 镜子里「重复证据」在场（完全重复＋同一失败面重复跑测＋失败测试身份在场） |
| ④ **1252 重放** | `test_30`／`test_33`／`test_34`／`test_35` 四例 | 改了验证目标测试文件后自跑绿 ⇒ 候选带标记、`select_best` **不选**；对照臂（只改源码）照旧入围；假绿不占新低标杆 |
| ⑤ **零回归** | `test_40`～`test_45` 六例 | 无账本事实不出节；**镜面之外的小节面逐字节不变**；旧格式会话不崩不造数；五类闭集／budget／abort_kind 零动；册外零 CLI |
| ⑥ 法册面 | `test_01`～`test_06` 六例 | 第 21 种在册；全书合计 1.00；**长效档覆盖后仍 1.00**；相判定步集⊂计划册步 id；两相步集不重叠；段缺 ⇒ 拒载；`land_tools` 缺 ⇒ 拒载 |
| ⑦ 端到端 | `test_24_engine_end_to_end_mirror_reaches_context` | 真引擎跑两轮 ⇒ 镜面进**真会话**的装配面（不是手工喂的），如实标「0 次跑测」、带 CTX-20 凭据、**送到模型面前且渲染未失败关闭** |
| ⑧ 渲染去向 | `test_25_render_policy_declares_mirror_destination` | 渲染政策件必须声明 `progress-mirror`（漏声明即渲染失败关闭——§四那个洞） |
| ⑨ 折叠面 | `test_10`～`test_16` 七例 | 0 次跑测如实标；两相反转（纯函数面）；**相判定零新阈值**；尝试对 F 的影响；重复证据在场；预算镜像只报事实；**折叠纯函数零 LLM** |

**既有两处随册现数改**：`test_ctx_cold_hot.py`（kind 20→21；intent-history .04→.01）、`test_b61_park.py`（kind 20→21）——只改现数，零行为改动。

---

## 七、验证读数（pyenv 3.14.4 shims 前置；PATH 含 elan/cargo）

- **新考题**：`Ran 31 tests —— OK`（门同口径 unittest）。
- **全量 runtime 套件**（与门同口径，`unittest discover -s tests -p "test_*.py"`）：
  `Ran 2908 tests in 691.077s —— FAILED (failures=9, errors=1, skipped=19)`＝**10 件红，全在
  `py/known-reds.toml` 在册名册内，零新增红**。逐件对账：
  - **10 件红全在册**：`test_ctx_batch6_dump` 三件（`test_forced_inline_big_dump_rejected` 在本机是
    error 形态，其余两件 fail）＋`test_ctx_batch5_expand` 一件＋`test_enforcement_registry` 一件
    ＋`test_live3_wrapup_nudge` 一件＋`test_seat_parity` 一件＋`test_selfhost_bridge` 三件。
  - **本批引入并当场修净 4 件**（§四那条洞的连带面）：`test_ctx_batch2b` 两件＋`test_ctx_body_hash`
    一件＋`test_ctx_batch29_toolspecs` 一件——根因＝新 kind 未在渲染去向政策件登记（渲染失败关闭）。
    **首跑时打红、当场修、终跑绿**，未留红入仓。
  - **较批前基线少 2 件**：`test_ctx_batch82_handbook::test_cli_check_green` 与
    `test_handbook_freshness::test_docs_handbook_is_current_projection`——本批**随批机械重渲
    `docs/HANDBOOK.md`**（§四第 3 条）⇒ 这两条「投影陈旧」预存在红随之转绿（少红，非新红）。
  - 对照批75 读数（`2877 tests／12 failed+1 error／20 skipped`）：本批 `2908 tests`＝＋31（本批新考题
    31 例），红件 `10 < 13`；**零新增红**。
  - 另：`test_taskbook::test_pos_five_checks_green` 在批75 基线红（其时 AGENTS.md 与重渲面有差），
    在 `e3937a8` 干净 worktree 复跑**绿**（b75 同批已重渲 AGENTS.md）——批78 基线即绿，非本批引入。
- **门禁 27 道**：批前基线 **22/27**（红 5：核签／提交门／聊天口／执法登记／真机运行时）→ 收工 **23/27**
  （红 4：核签／提交门／聊天口／执法登记）——**零新增红**；唯一位移是**真机运行时门由红转绿**（见下）。
- **AGENTS.md**：`python3 py/guide.py --agents` 重渲后 `git status` **零 diff**（红线守住，未手改一字）。
- **单门**：装配器自检 110/110（21 kind）；覆盖 243/243；符号 243 公式／491 符号（0 缺）；词册 66/66 在册；防漂 8 声明×8 检查绿；视图与重渲一致；自检 58/58；自报三查绿。

### 门禁逐门对照（批前 `e3937a8` 基线 vs 收工）

| 门 | 批前 | 收工 | 同形？ |
|---|---|---|---|
| 核签 | 红（96/98 签核包；资产漂移 A1–A5） | 红（同形——A5 随已批改动更新，签核包仍待人重产重签） | ✅ |
| 提交门 | 红（钩子 45f5561 失效，须重产重签） | 红（同） | ✅ |
| 聊天口 | 红（115 checks，既有缺席面） | 红（同） | ✅ |
| 执法登记 | 红（三查②：语义钉指向红门） | 红（**同形逐字**：三查②败——语义钉所指门「提交门」在台账最新行为 reject） | ✅ |
| 真机运行时 | 红（batch82 handbook 件级既有陈旧红） | **绿**（32 件钉面全绿——本批随批机械重渲 `docs/HANDBOOK.md`，其陈旧红消） | ⬆️ **由红转绿**（少红，非新红） |
| 其余 22 道 | 绿 | 绿 | ✅ |

**收工读数**：`27 道门：23/27 绿`，红 4＝核签／提交门／聊天口／执法登记（`{"tool":"gates","status":"reject",
"detail":{"failed":["核签","提交门","聊天口","执法登记"]}}`）。台账最新行＝`commit c3a716c`（＝HEAD）／`dirty=false`（跑门行照先例不入提交）。

**执法登记门的红因位移（如实说明，非新红）**：批前读数两条红——① 台账最新行 commit≠HEAD（跑门时工作区脏，跑完即对齐）；
② 候选面被手改（**预存在**：基线 HEAD `e3937a8` 的干净 worktree 里现算 vs 盘上已差 5 行）。本批**候选面随批机械重渲**
（输入面变了：新增 `runtime/sihruntime/mirror.py` ＋ 改 `py/context_assembler.py`／`engine.py`／`convergence.py`／`context.py`，
命中数与示例行号随之变 ⇒ 8 行差），②消；①随「提交后重跑」自愈。收工读数＝**红 1 处：三查②**——
语义钉所指门「**提交门**」在台账最新行是 reject（**预存在红门**），故本门仍红（与批75 基线同一形态、同一措辞）。

---

## 八、红线逐条对表

| 红线 | 处置 | 说明 |
|---|---|---|
| 考场机零动作 | ✅ 守住 | 零跑批、零碰题库、零改 `runtime/bench/runner.py`；卷面验证目标注入留了 `Engine.create(verify_targets=…)` 接口，**接线候同步批** |
| AGENTS.md 零改动 | ✅ 守住 | 走官方通道 `py/guide.py --agents` 重渲后**零 diff**（本批未新增 `py/` 件 ⇒ 地图数字不动） |
| pyenv 3.14 | ✅ 守住 | 3.14.4（shims 前置；PATH 含 `~/.elan/bin`、`~/.cargo/bin`） |
| `--no-verify` 带门禁红入仓 | ✅ 守住 | 照 b62/b63/b67/b75 先例带红入仓；红形照实落门禁台账（`core/law/gate-ledger.ndjson` 跑门行**不入提交**） |
| 登记册新公式 ≤2 | ✅ 守住（**0 条**，明示取舍） | 见 §九 |
| 五类闭集／budget／abort_kind 零动 | ✅ 守住 | `reason_codes.closed`／`dropped_why.closed`／judge-adapters outcome／failure-class names／bank abort_kind 全零动（考题 test_43／test_44 钉） |
| 判卷零 LLM | ✅ 守住 | 镜面折叠、相判定、护栏判定全为账本面集合运算与机械解析；引擎不调模型、不预测 |
| 预测式停机判据整体不立项 | ✅ 守住 | 引擎**不预测**「这会话会不会进步」——只折账，端事实，判断交回模型（用户两针的正面） |

**两条明示偏离（如实落账，未藏）**：

1. **法源多动一件**：`core/law/assets.toml`（A5 行）——渲染政策件是**整件 sha 绑定**的资产，本批改了该文件
   ⇒ 声明须随已批改动更新（A5 basis 里写明的 b58 先例）。**签核包与签名仍待人重产重签**（核签门形态不变）。
2. **生成物随批机械重渲 ⇒ 一条预存在红随之转绿**：`docs/HANDBOOK.md` 随批重渲（§四第 3 条），
   其「投影陈旧」红（`test_handbook_freshness` ＋ `test_ctx_batch82_handbook`）**随之转绿**，
   并连带**真机运行时门由红转绿**（门禁 22/27 → 23/27）。这是**少红**不是新红，且是本批输入面变化
   逼出来的机械重渲（照批53–57 每批先例），非本批藏红。

---

## 九、明示取舍一则：**登记册零新增公式**（≤2 的 0）

工单给的是「≤2（预计 0–1 条：相判定，数据驱动无拟合参数）」。本批落 **0 条**，理由三条：

1. **判据已住法册数据件**：相判定（CONV-07）与冷热对转判据落在 `core/law/context-kinds.toml` 的
   `[progress_mirror]` 段——判据住法源侧数据件、代码只求值，与本仓「两根结构」一致；**不另起数学册条目**。
2. **升格模型册要随签核链**：新公式入册须走 `intake --write` 产新签核包 ⇒ 核签门 detail 变（本批红门之一，改动即扰红名单）。
3. **模型册变更会改 `generated/model/identities.tsv` ⇒ AGENTS.md 须重渲** ⇒ 直接撞「AGENTS.md 零改动」红线。

**候办（不在本批）**：若要把「相判定」升格成数学册正式条目（如 `CONV-07` 落 `session-convergence.toml`），
须同批走 intake→签核→witness 链，并同批重渲 identities.tsv 与 AGENTS.md——**候裁定**。
**近邻探针证据**（已落 `experiments/rigs/_sup-b78/probe-readout-phase.jsonl`）：L1–L4 全空、L5 弱邻居 ≤0.027
（CTX-24／INT-06／AGT-38）⇒ 本件语义对象与既有公式**独立**，不入册不撞既有法条。

---

## 十、遗留与候办

- **卷面验证目标接线候同步批**：`Engine.create(verify_targets=…)` 已开接口但**考场机零动作**⇒ 本批考场机不传 ⇒
  假绿护栏在本批只认「会话观测到的失败测试所属文件」这一源（1252 重放正是靠它命中的）。接线另单。
- **假绿护栏的判定面依赖工作区 diff**：`_conv_archive_best` 取工作区补丁文本（`workspace_diff`）——抽不出 diff ⇒ 本轮不入围（照旧）。
- **预算镜像的墙钟**取会话目录创建时刻（账本无时间戳，机械可重放）——不是模型思考时长。
- **A5 签核包待人重产重签**（渲染政策件整件签）——本批只更新声明，未越权自签。
- **模型册升格**候裁定（见 §九）。

---

## 十一、收工回执

新 HEAD **c3a716c**（批前基线 `e3937a8`）＋新考题 **31 例**（工单五条考题）＋主仓回归**零新增红**读数：
门禁 **23/27**（红 4：核签／提交门／聊天口／执法登记＝批前红名单逐门同形，真机运行时门由红转绿）、
全量 runtime 套件 `2908 tests / 9 failed + 1 error / 19 skipped`
（10 件红**全在** known-reds 在册名册内；本批引入的 4 件当场修净；两件 handbook 预存在红随批机械重渲转绿）。

**三病例重放读数**：**1031 镜子出现「0 次跑测」＝是**（200 轮 0 次跑测如实标，不冒充全绿）；
**905 重复证据在场＝是**（完全重复＋同一失败面重复跑测在镜面里）；**1252 假绿被拒＝是**
（改验证目标测试文件后自跑绿的候选带标记，`select_best` 不选它；对照臂只改源码照旧入围）。
