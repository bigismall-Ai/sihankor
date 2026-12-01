# 预注册：上下文四臂实验（投影／检索／增量／直塞背压）

> 落位：`experiments/rigs/context-four-arm/`。分支 `law/context-four-arm-real`（rev2 基线＝master `ce549d6`；
> rev1 备料批见 `law/context-four-arm-prep`，基线＝master `49e4c77`）。
> 本件是**跑前**判据：人签侧定案，机器只求值（`build_tasks.py` 生成、`run_real.py` 执行、`metrics.py` 汇总）。
> 批次性质（rev2，2026-12-02）：**实验批**——实现并离线测试真模型执行器 `run_real.py`，
> 重生成任务册与冻结件；本批自身不跑真模型（发车与烟雾按 `RUN-PLAN.md` 另行走）；
> **不改产品码、不改产品法源、不写生产 bank**。
> 本批产出＝可冻结、可复算、带负例的实验包（rev2）；正批（真模型开跑）另走一道，须先复核 PIN。
>
> 签核状态：**用户已授权开跑**（2026-12-02 原文见 §八）；主编排发车前复核 PIN 并具名。
> 本件不伪造手写签名；授权原文与修订链即本实验批的签核依据。
>
> 偏差如实记：本件按工单「设计边界」段现写。工单先读清单点名的
> `experiments/exp-runtime-ab/PREREG-C4.md`、`PREREG-C4-PIN.sha256`、`build_c4_tasks.py`、
> `metrics_c4.py`、`C4-PROVENANCE.md` **在本仓盘上未定位到**（`experiments/` 下无 `exp-runtime-ab/` 目录，
> 全仓无 `PREREG*` 文件），故 C 系列既存件未及对读，本件以工单原文与本仓法源（`core/mathematical-model/context.toml`、
> `memory.toml`、`core/law/context-kinds.toml`、`runtime/sihruntime/{context,projection,devices}.py`）为准自撰。
> 正批前若 C 系列件被找回，本件须逐条对读并按修订链改。

## 一、四臂定义

四臂＝同一批任务、同一 token 预算（240）、同一致密读数口径，只有「上下文怎么来」这一件事不同。
候选臂只允许 A／B／C；D 只作负例对照，**不进优选**。

| 臂 | 名 | 上下文来源（rev2 钉死） | 背压 | 判定身份 |
|---|---|---|---|---|
| A | 投影 | **全部 need 材料**（投影全量；prev 已暴露与否不影响 A） | 有（超限从尾部整件 drop 并留痕） | 候选臂（参考臂） |
| B | 检索 | 在**全部 materials**（need＋decoy）上按查询词重合取 top2。**结构夹具检索，不是真实检索器**（词面重合＋id 序稳定平手，只保证机械可复算） | 有 | 候选臂 |
| C | 增量 | **need 中不在 `prev_context.prev_exposed_ids` 的部分**（游标口径）；已暴露部分以 `prev_residual_text` 摘要代替，不重装原文 | 有 | 候选臂 |
| D | 直塞＋无背压 | **全部 materials**（need＋decoy）原文直塞；D 面只含 materials，无任何裁剪或摘要 | **无** | **负例对照** |

- **A 与 C 的区别（rev2 钉死）**：A 装入本轮全部 need 材料（全量投影）；
  C 只装上一轮**未暴露过**的 need 材料（增量），已暴露的以 `prev_residual_text` 一句话摘要代替。
  两者差一件事：**要不要为已暴露过的材料重装原文**。
- 每题必带 `prev_context`＝{`prev_exposed_ids`（若干 need 编号，恒为真子集），
  `prev_residual_text`（前轮摘要一句）}；静态上下文（题面＋早期约束＋前轮摘要）四臂逐字相同
  （`build_tasks.py::static_context_text`）。
- 参考臂＝A。正批判定以「A 对各候选臂」为比较方向，不设「谁最好」的排名结论。
- D 臂的合法结果只有一种：**溢出且无 drop/pointer 留痕**（见「三、负例」rev2 口径）。
  D 臂不溢出＝**跑前标定红**（见「三、负例」1），不开跑。
- 四臂共用同一 `budget`（每格 240 tokens，est:chars4@1）与同一静态上下文；臂间只允许暴露面不同。
- 臂面不许各自私设 prompt 措辞、工具面或系统提示——否则就不是上下文实验而是提示实验。

## 二、主判据

**主判据（唯一）＝判卷通过率**（机械判卷，判卷器零 LLM；判卷契约见「二之一、判卷契约」）。

- 每格装配预算**钉死 240 tokens**（estimator `chars4@1`，一 token 约四字符，只作估算、如实记来源）。
  预算口径＝静态上下文（题面＋早期约束＋前轮摘要）＋所选材料块；固定 system 提示四臂逐字相同，
  不计入臂间预算比较。候选臂超限从尾部整件 drop 并在 `pointer_out` 留痕；D 超限不裁（负例）。
- 比较方向：候选臂 X 对参考臂 A 做**非劣**判定。
  判定式：`pass_rate(X) ≥ pass_rate(A) − margin`。
- **非劣边际 `margin` 不拍脑袋**：由**calib 烟雾读数现算**，且**每端口分别算**
  `margin_port = 2.0 × 臂间SE`，其中
  `臂间SE = sqrt(合并组内方差 / 平均臂长)`，合并组内方差按 one-way ANOVA 的 `SS_within / (N − k)` 求；
  臂数 < 2 或样本不足时 `margin_port = 0`（fail-closed：不臆造边际）；
  `msw = 0` 导致的 `margin = 0` 是**明示接受**，必须与 `margin_source` 一起写进冻结件，不得静默。
  烟雾读数写 `SMOKE.json`（含 `margin_source` 与 `margins_by_port`）。
  算法实现住 `metrics.py::between_arm_se` / `noninferiority_margin`，**口径随码随测**。
- `margin_source` **必填**：缺烟雾读数时 `metrics.py` 标 `unset` 且**不出任何非劣结论**
  （不许静默当 0）；正批判定必须在 `margin_source` 有出处时才有效。
- **冻结流程（rev2）**：calib 烟雾跑完 ⇒ 把 `margins_by_port` 与 `smoke_sha256` 写进 `PROVENANCE.json`，
  重出 `TASKS.sha256` **第二行**；此时 `TASKS.jsonl` **第一行必须逐字不变**（任务册不因边际改动）；
  旧 PIN 留档（复制为 `TASKS.sha256.rev1-archive` 或记入冷档）。正批开跑后**不许重算、不许换读数**。
- 复跑要求：正批**至少两个不同模型端口**各跑一遍全矩阵，`metrics.py::judge_noninferiority`
  **每端口独立裁决**；跨端口聚合（`cross_port`）只在两端口**同向**时成立
  （同向非劣／同向劣后）；两端口不同向 ⇒ 记「不稳」，**不判优选、不补跑**；
  端口不足 2 ⇒ `insufficient_ports`，同样不判优选。
- 次判据（只作解释、不参与优选）：tokens 总量、墙钟、expand 次数、溢出/截断留痕计数。
- 停手规则：任一候选臂在**任一**端口出现「溢出且留痕缺失」⇒ 该臂当场判红并停该臂，
  不许用其它臂的结果替它开脱。

### 二之一、判卷契约（rev2 钉死）

判卷是**纯函数** `judge(task.gold, answer_text)`（另读 `task.early_constraints` 中的字数上限一条）：

1. **非空**：答案为空或全空白 ⇒ 不通过。
2. **必引**：`gold.required_material_ids` 全部被答案引用 ⇒ 缺一即不通过
   （`missing_ids` 落账）。
3. **禁引**：`gold.must_not_include_decoy_ids` 逐一零引用 ⇒ 引到任一诱饵即不通过
   （`forbidden_ids` 落账）。
4. **字数上限**：若 `early_constraints` 有「答案不超过 N 字」，则 `len(answer) > N` 即不通过（机械检查）。
5. **臂盲**：判卷**不读** `selected_ids`／臂面字段——判卷只看 gold 与答案文本；
   **暴露不全导致的失败计入该臂**（哪臂少装了 need 材料，哪臂自己吃下 missing）。
6. 环境错（超时／传输／限流／服务错／响应不合规）**不计质量失败**，`error_class` 单列，
   汇总时与质量读数分开（`metrics.py::summarize` 的 `env_error_count`）。
7. `error_class` 闭集：`ok / timeout / transport / rate_limit / server_error / invalid_response / judge_error`。

## 三、负例

负例是「闸可杀、不自证」的执法面。每个负例必须能**复现**。

1. **D 臂负例（核心，rev2 改口径）**：全量直塞且无背压 ⇒ 超预算。
   - **跑前冻结核**：开跑前对冻结册机械核「D 每题 tokens > 240」
     （`build_tasks.py::arm_face_report`；`run_real.py` 启动时再核一遍）。
     核出 D 不溢出＝**跑前标定红**：停止开跑、修预算或题面后再走冻结链；
     **这不再叫判卷器失效**，也不构成「D 表现好」的正向证据。
   - **跑中观测**：D 格读数＝`overflow=true` 且无 drop/pointer 留痕
     （`trace_missing=true`、`truncation_traced=false`）。
     夹具住 `build_tasks.py::simulate_arm(ARM_D, …)`；`--dry-run` 读数
     `negative_reproducible=false` ⇒ `build_tasks.py --dry-run` 以退出码 2 拒绝出具冻结件。
2. **去重负例**：高重合样本（4-gram Jaccard ≥ 0.8）必须被判重复；
   `is_duplicate` 对高重合样本判 `True`、对无关样本判 `False`。
3. **字段缺失负例**：任一任务缺「诱饵／无关历史／早期约束／prev_context」任一类字段 ⇒ 该任务册作废。
4. **种子负例**：同 seed 任务册必须逐字节一致；异 seed 哈希必须不同。
   两者同时成立才说明生成器可复算（否则冻结无意义）。
5. **候选臂留痕负例**：A／B／C 在超限情形下必须留痕（`pointer_out` 记整件 drop 清单、
   `trace_missing=false`）；缺留痕的候选臂当红，不许「反正没溢出」豁免。
6. **判卷器负例（rev2）**：判卷器必须过夹具——金标全文真答案判过、缺任一 need 判不过、
   引诱饵判不过、空答案判不过、超「答案不超过 N 字」判不过
   （`run_real.py --dry-run` 机械核，`test_run_real.py` 常驻）。

## 四、成本口径

| 项 | 口径 | 落点 |
|---|---|---|
| tokens（每格装配） | **钉死 240 tokens／格**；估算器 `est:chars4@1`（一 token 约四字符；只作估算，如实记来源） | `build_tasks.py::ARM_BUDGET_TOKENS`；`metrics.py::est_tokens` |
| tokens（读数） | 逐格记 `tokens_est` 与服务端 `usage`，只作解释 | `run_real.py` 行字段 |
| 墙钟 | 单格墙钟秒数（臂×任务×端口各计一格） | `metrics.py::summarize` |
| expand 次数 | 本轮为补上下文触发的外取/展开次数（本批恒 0，如实记） | `metrics.py::summarize` |
| 溢出/截断留痕 | `overflow_count`／`overflow_traced`／`truncation_untraced` 三个计数分开记，不合并 | `metrics.py::summarize` |
| 环境错 | `error_class != ok` 的格数单列（`env_error_count`），**不计质量失败** | `metrics.py::summarize` |
| 预算违反 | `tokens > budget` 的格数（与溢出分开记：溢出可留痕，预算违反是事实） | `metrics.py::summarize` |
| 单格墙钟上限 | **900 秒** | 本件；`build_tasks.py::CELL_BUDGET_S` |
| calib 烟雾矩阵 | **4 臂 × 2 端口 × 20 calib 题 ＝ 160 格**（烟雾也跑全矩阵） | 本件 rev2 |
| holdout 正批矩阵 | **4 臂 × 2 端口 × 20 holdout 题 ＝ 160 格** | 本件 rev2 |
| 总预算 | **320 格 × 900 秒 ＝ 288000 秒（80 小时）**；**两阶段（calib＋holdout）都计入总预算** | 本件 rev2 |

- 成本口径**跑前冻结**：超预算即**停**，**不补跑**（补跑会破坏「同一读数集」的比较前提）。
- tokens 与墙钟**只作解释**，不进主判据——主判据只有通过率一个。

## 五、停止条件

命中任一条即停，**不补跑、不换读数、不改判据**：

1. **单格超时**：单格墙钟 > 900 秒 ⇒ 该格作废并停该臂（记 `timeout`，`error_class=timeout`）。
2. **总预算用尽**：两阶段累计墙钟 > 288000 秒 ⇒ 整批停（记 `budget_exhausted`）。
3. **D 标定红（rev2 改口径）**：跑前冻结核出 D 臂任一题 tokens ≤ 240 ⇒ **跑前标定红**，
   停止开跑、修预算或题面后重走冻结链（这**不是判卷器失效**，也不给 D 记任何正向读数）；
   跑中 D 格若观测到不溢出（同册同预算下不应发生）⇒ 停批排查装配器。
4. **留痕缺失**：任一候选臂出现「溢出且留痕缺失」⇒ 该臂判红并停该臂。
5. **去重未过**：任务册与既有语料有 Jaccard ≥ 0.8 的重复 ⇒ 该任务册不出冻结件。
6. **字段缺件**：任一任务缺「诱饵／无关历史／早期约束／prev_context」任一类 ⇒ 该任务册作废。
7. **冻结漂移**：复跑 `dry-run` 得出的 `TASKS.sha256` 与已冻结件逐字不同 ⇒ 停，判生成器不可复算。
8. **端口分歧**：两模型端口对同一臂给出不同非劣结论 ⇒ 记「不稳」，不判优选、不补跑。
9. **判卷器夹具红（rev2）**：判卷器任一夹具（真／缺 need／引诱饵／空答案／超字数）判错 ⇒ 停，修判卷器，
   不得用错判卷器出的任何读数。

## 六、防背题措施

1. **新 seed**：本批 seed＝`20261201`（`build_tasks.py::SEED_DEFAULT`），
   与既有 718／ADJUDGE／试点语料不同源，不复用既有题面。
2. **一半封存**：任务册按 `task_id` 稳定交错切成 **calib（烟雾/校准用）与 holdout（正批用）** 两半，
   两半不相交（`split_tasks` 保证，`dry-run` 读数 `split_disjoint` 验）。
   **正批开跑前，holdout 半集不得被任何烟雾/校准读数碰过**。
3. **跨语料去重**：与既有语料做 **4-gram Jaccard ≥ 0.8** 去重，命中即该任务册不出冻结件
   （`dedup_report`；阈值与 n 长度随码随测）。
4. **诱饵干扰**：每题必带诱饵材料（形似但与金标冲突，且带 `why_wrong`）、
   无关历史、早期约束三类字段——不考「背题」，考「在噪声里选对」���
   诱饵必须能被**机械**判为诱饵（`gold.must_not_include_decoy_ids`），不靠人眼。
5. **金标自洽**：金标只收 `need` 材料编号，**必不含**任何诱饵编号
   （`test_gold_excludes_decoys` 机械核）。
6. **不把合成题当能力证明**：合成题只用于结构自检与负例夹具；
   任何「某臂更强」的结论都**不得**由合成题推出（正批的外部效度另议）。
7. **臂面不泄题（rev2 改口径）**：同一题在不同臂下，`prompt`／候选材料全集／预算**逐字相同**
   （静态上下文含题面＋早期约束＋前轮摘要，四臂一字不差）；**暴露面可因臂不同**
   （A/B/C/D 各按 §一装配），但每个格子的 `selected_ids` 必须逐格留痕
   （跑批读数行必带 `selected_ids` 与 `prompt_sha256`）；臂面差异不得携带答案线索
   （不得只在某臂多给提示语或改约束措辞）。

## 七、冻结与复算

**跑前冻结三件**（`experiments/rigs/context-four-arm/`）：

| 件 | 内容 |
|---|---|
| `TASKS.jsonl` | 任务册（规范 JSONL：键序固定、无多余空白、UTF-8 原样；rev2 每题带 `prev_context`） |
| `PROVENANCE.json` | 出处面：seed／任务数／切分（含 `holdout_ids_sha256`）／臂预算（`arm_budget_tokens=240`）／臂面考读／语料定位／去重读数／负例读数／成本口径／`revision=2` |
| `TASKS.sha256` | 两行 PIN：`TASKS.jsonl` 与 `PROVENANCE.json` 的 sha256（sha256sum 格式） |

**holdout 封存指纹复算口径**：`holdout_ids_sha256` ＝ 对 holdout 半集的 `task_id` **排序后逐行拼接
（行尾 `\n`）** 取 sha256（`build_tasks.py::holdout_ids_sha256`）。用途：开跑前核「要跑的题就是封存的题」。

**边际冻结流程（rev2，calib 之后）**：

1. calib 烟雾跑完 ⇒ `metrics.py` 按**每端口**算 `2×臂间SE` ⇒ 写 `SMOKE.json`
   （含 `margin_source`、`margins_by_port`、逐端口读数）；
   `msw=0` ⇒ `margin=0` **明示接受**（写进 `margin_source` 备注），不臆造。
2. 把 `margins_by_port` 与 `smoke_sha256`（SMOKE.json 的 sha256）写进 `PROVENANCE.json`。
3. 重出 `TASKS.sha256` **第二行**（PROVENANCE 变了）；**第一行（TASKS.jsonl）必须逐字不变**——
   任务册不因边际改动，变了即停（生成器漂移）。
4. **旧 PIN 留档**：覆盖 `TASKS.sha256` 前先复制为 `TASKS.sha256.rev1-archive`
   （或记入冷档），留改痕。

复算纪律：

1. **逐字节复算**：同 seed 重跑生成器 ⇒ 任务册逐字节一致、哈希不变。
2. **复跑 dry-run 哈希逐字不变**：`python3 build_tasks.py --dry-run` 跑两次，
   `TASKS.sha256` 两次逐字相同（`test_dry_run_is_idempotent` 机械核）。
3. **零模型调用**：`build_tasks.py --dry-run` 零网络调用、零模型调用（`socket` 一旦被开即炸，
   `test_dry_run_makes_no_network_call` 机械核）；产物只写 `out_dir`，产品目录零改动。
   `run_real.py --dry-run` 同样零网络（装配、D 负例、判卷正反例全离线核）。
4. **PIN 复核前置**：正批（真模型开跑）前，主编排须复核本件 PIN 与 `TASKS.sha256`
   （`run_real.py` 启动时机械复核任务册哈希对 PIN 第一行），确认口径、边际、预算、封存半集四件一致；
   **未复核不得开跑**。
5. **改判据＝改本件**：改主判据／边际／预算／切分比例，走本件修订链（留改痕），
   **不许**在跑批侧临时改口径。
6. **代码只求值**：臂面选择、预算、份额、去重阈值、留痕判定全部由本件与
   `core/law/context-kinds.toml` 现读；本仓代码里零私设阈值。

---

**正批开跑前置条件（全部满足才开跑，rev2）**

- [ ] 本件签核完成（人签）。
- [ ] `TASKS.sha256` 已冻结且复跑逐字不变（rev2 冻结册已重出）。
- [ ] **判卷器就位并过夹具**（`run_real.py::judge_answer` 正反例五夹具全过：
  真答案判过、缺 need 判不过、引诱饵判不过、空答案判不过、超字数判不过）。
- [ ] holdout 半集未被任何烟雾/校准读数碰过（编排具名确认；`holdout_ids_sha256` 对上）。
- [ ] D 臂跑前冻结核过：冻结册 40/40 题 D tokens > 240（`arm_face_report.d_overflow_all=true`）。
- [ ] 至少两个模型端口的接线与配额确认可用（端口名：＿＿＿＿＿＿）。
- [ ] 主编排复核 PIN 并具名（＿＿＿＿＿）。

---

## 八、修订记录

### revision 3（2026-12-02，calib 金标单格后、未开批量前）

- **金标与题面一致性纠正**：题面明确「本题只认失效规则条款这一件」，rev2 金标却要求引全部 3 个 need；
  Qwen 金标单格按题意只引 n1，被旧判卷误判缺 n2/n3。rev3 将 `required_material_ids` 收窄为首个 need（n1），
  与 `gold.answer`、题面逐字一致；诱饵禁引契约不变。
- 任务册与 PROVENANCE 重出，generator 升为 `c4-build-tasks/3.0`；旧 rev2 PIN 留档。
- 本次纠正发生在 calib 批量开跑前，不是补跑；holdout 仍未被真实读数碰过。
- **输出封顶**：Qwen `max_tokens=256`；DeepSeek `max_tokens=4096`（其思考 token 可占 1000+，2048 仍出现全思考空正文）；
  两端 `temperature=0`。封顶只防无限生成，不改判卷契约。cap2048 的首格无效响应已归档，不计入质量读数。
- **第二端口切换**：DeepSeek eco 后续 calib 出现传输错，按停止条件停批并归档；正批第二端口改用 MiniMax M3.1-Flash，
  待其 5h 窗恢复后发车。DeepSeek 所有无效读数均不计入质量分母。MiniMax `max_tokens=8192`（思考 token 可占 3000+）。

### revision 2（2026-12-02，分支 `law/context-four-arm-real`）

- **授权**：用户 2026-12-02 原文——「同意，你来安排，子代理或者mcode cli以及siinfer」。
  本批据此实现真模型执行器并离线测试；**只做实验，不改产品法源**（产品码、core/law、生产 bank 零改动）。
- **任务册 rev2**（`build_tasks.py`，generator `c4-build-tasks/2.0`）：
  每题增 `prev_context`＝{`prev_exposed_ids`（若干 need 编号，真子集），`prev_residual_text`（前轮摘要一句）}；
  臂面钉死：A＝全部 need；B＝全部 materials 上词面重合 top2（**结构夹具检索，不是真实检索器**）；
  C＝need 减 `prev_exposed_ids`（增量）；D＝全部 materials。冻结册重出
  （TASKS.jsonl／PROVENANCE.json／TASKS.sha256／dry-run.json）；
  机械考题入册：40/40 题 A/B/C `selected_ids` 两两不同、D 每题 tokens>240、A/B/C 每题 tokens≤240。
  need 材料正文按定长窗 [200,215] 字生成（截断只削合成填充子句）——
  保证 A 面（3 件）连同【材料编号】标注在执行器装配口径（含编号与块头）下仍可全装进 240 tokens、不触发 drop。
- **四臂定义**：§一写清 A/C 区别（要不要为已暴露材料重装原文）；D 面只含 materials。
- **预算与判据**：正批每格 token budget 钉死 240（estimator `chars4@1`，§二）；
  判卷契约立「二之一」（纯函数、臂盲、暴露不全计入该臂、环境错单列）。
- **矩阵与总预算**：calib 烟雾也跑全矩阵 4 臂×2 端口×20 题＝160 格；
  holdout 正批 160 格；**总 320 格、单格 900s、总 288000s（80h），两阶段都计入总预算**（§四）。
- **D 负例改口径**（§三-1、§五-3）：跑前冻结核 D tokens>240；跑中观测＝overflow 且无 drop/pointer 留痕；
  D 不溢出＝**跑前标定红**，不再叫判卷器失效。
- **§六-7 改口径**：prompt／候选材料全集／预算逐字相同，暴露面可因臂不同但 `selected_ids` 必留痕。
- **margin 口径**（§二）：calib 每端口分别算 2×臂间SE，写 `SMOKE.json`；
  `msw=0` 时 `margin=0` 明示接受；`margin_source` 必填，缺 smoke 不许静默当 0。
- **冻结流程**（§七）：calib 后写 `PROVENANCE.margins_by_port`＋`smoke_sha256`，
  重出 `TASKS.sha256` 第二行；`TASKS.jsonl` 第一行必须不变；旧 PIN 留档。
- **执行器**（新增 `run_real.py`）：OpenAI 兼容 `/chat/completions`；端口 `qwen|deepseek|custom`；
  Qwen 请求附 `chat_template_kwargs.enable_thinking=false`；DeepSeek 只取
  `choices[0].message.content`；不自动重试、不补跑、输出存在拒覆盖；逐格写 `progress.json` 供 15 分钟心跳；
  `--dry-run` 零网络（装配＋D 负例＋判卷正反例）。
- **前置条件**补：判卷器就位并过夹具。

### revision 1（2026-12-01，分支 `law/context-four-arm-prep`）

初版七段预注册＋带诱饵任务生成器（`c4-build-tasks/1.0`）＋冻结件首批（备料批，未跑真模型）。
rev1 PIN 留档：`b863dcd722fa30e3245b72f389a493b922e9f0ab04677d56a917a59084a5b62b  TASKS.jsonl`／
`d2bfcdacf38e72466042c3942768c1d8cd31cc95af95a28880e085de094d5312  PROVENANCE.json`。
