# AGENTFW-COVERAGE｜预研件 agent-framework 公理体系对表司衡仓覆盖报告

> **迁移第 0 号证据件·盘点稿，待用户确认。**
> 只读盘点＋三分类（已覆盖／未覆盖／同域冲突），不迁移任何东西、不写代码、不入册。
> 盘点日 2026-10-24。方法：预研件权威面（`agent-framework/tests/acceptance/acceptance_axioms.py` 逐条机械验，公理正文 `agent-framework/ARCHITECTURE_AXIOMS.md`）逐条对表本仓法源（8 本模型书 135 条＋9 公理＋20 道门）。可译表达式跑过 `py/probe.py` 机械撞近邻（记录见 §六）；译不了的标「概念级，未机械核」。
> 证据分三档标注：**已确定**（两边都有文件证据）／**建议**（执行者判断）／**待决策**（需用户拍板）。

---

## 一、总账数字（honest 口径）

| 档 | 条数 | 占比 |
|---|---|---|
| **已覆盖** | 26 / 35 | 74% |
| ——其中「已确定」两边文件证据齐全 | 21 | 60% |
| ——其中「概念级，未机械核」（有对应机制、无逐字公式） | 5 | 14% |
| **未覆盖**（预研件是迁移增量） | 8 | 23% |
| **同域冲突**（两套口径须裁定合流） | 1 | 3% |

一句话结论：**预研件七元组的骨架（账本／fold／唯一性／证据／人话／无反向／设备／潮汐）本仓基本都有，且多数更强（带 Lean 证书或已实装）；真正的增量全部集中在意图层的工程账面（判同收纳分离、IntentHypothesis、κ 入账）与一个已知最大合流点（ctx_version 两套定义）。**

先说一个重要背景：**迁移其实已经发生过两轮**——本仓 `core/mathematical-model/evidence.toml` 头注明来历＝预研件 `ARCHITECTURE_AXIOMS.md` §2.6（RUL iron-bird-laws）；`core/mathematical-model/intent.toml` 已把 `research/INTENT-MODEL.md` v5 锚为正式法源引用（RUL intent-dock-1，2026-10-24，指纹 5b32d563be3b9872 冻结）。本报告盘的是**剩余量**。

---

## 二、逐条对表（按预研件层归属，35 条）

图例：✅已覆盖（★＝本仓更强）｜❌未覆盖｜⚠同域冲突｜（概）＝概念级未机械核。

### 2.1 事件层（2 条）

| # | 预研件条目（指针） | 本仓对应物 | 判 |
|---|---|---|---|
| E1 | append-only 是结构不是规则：`UPDATE/DELETE` 被触发器拒（AXIOMS §2.1；acceptance A1） | **AX-APPEND**（`core/law/axioms/AX-APPEND.toml`＋Lean 证书）：追加语言内定义的项函数删不掉事件——代数命题级。执法面：`py/tide_poc.py` 哈希链、`core/law/material-events.ndjson` 只追加 | ✅★ 已确定。本仓更强：预研件是数据库触发器（工程面），本仓是带 Lean 证明的代数公理 |
| E2 | 哈希链：h₀=GENESIS、prevᵢ=hᵢ₋₁、链自洽、seq 连号（AXIOMS §2.1；acceptance A2×4） | **AX-HASH**（内容哈希 iff 相等，Lean 证书）＋执行根实装：`py/tide_poc.py:57` GENESIS＝16 个 0、prev 逐条链接；RUL rust-core-v0（事件哈希＝sha16(prev｜type｜payload)，Rust 核同步） | ✅ 已确定。公式本体与执法面两边齐 |

### 2.2 状态层（2 条）

| # | 预研件条目 | 本仓对应物 | 判 |
|---|---|---|---|
| S1 | fold 确定性：同 L 两次 fold 相同（acceptance A3a） | **THM-02** 增量即全量（`tide-transaction.toml`）＋真机对表门「双跑确定性」（`py/gates.py` 第 15 道，`py/ironbird/crosscheck.py`） | ✅ 已确定。确定性被定理＋门双向执 |
| S2 | **fold 幺半群同态三律**：结合律／单位元／同态核是等价关系（AXIOMS §2.2；acceptance A3b/c/d） | **无对应公式**。GRA-02 只用了 fold（`G_prov = fold(L, invocation)`）没立同态律 | ❌ 已确定（机械核：两种写法 probe 均 parse=unsupported、L1–L4 零命中，见 §六）。落位建议：`tide-transaction.toml` 补三条（语言可表达 `fold(append(L1,L2))=…` 形）；工程价值低——AX-APPEND 已撑住结构面，属数学完备性增量 |

### 2.3 权威源层（5 条）

| # | 预研件条目 | 本仓对应物 | 判 |
|---|---|---|---|
| R1 | 唯一性 DOF≤1：同语义身份第二个 active 机械拒（AXIOMS §2.3；acceptance A4） | **NPL-02** 机械判重（同口同规格登记即拒）＋内核对表门：全册身份重算与 `generated/model/identities.tsv` 逐行逐字节零差（`py/gates.py` 第 16 道，RUL rust-core-v1） | ✅★ 已确定。本仓更强：判重＋重算门＋`py/probe.py` L1–L3 三层近邻（canon／换名／骨架） |
| R2 | R 是偏函数：每语义身份恰一 Φ（acceptance A5） | fact_id 全局唯一（整目录加载撞 id 即拒，`py/intake.py`）＋identities 重算 | ✅ 已确定 |
| R3 | R = fold_R(L)：定义域＝fold 出的集合 | **GRA-02** 血缘出自账本 | ✅ 已确定 |
| R4 | 身份三档派生（机械哈希／人签／等价退人）＋canonical 哈希＋grammar_version（WIRING_BATCH A1/A2/A5，MOC 三档拍板） | **AX-ALPHA**（canon(rename(P))=canon(P)，Lean 证书）＋**AX-CANON-SUBSET**（parseable ∨ mark unsupported——正是三档的「子集外不自动派生」）＋model@内容哈希头＋铭牌换装口径（`py/probe.py` SIM_NAMEPLATE） | ✅★ 已确定。本仓更强：两条带 Lean 证书；预研件档 C「等价冲突退人」对应 NPL-03 疑似退人不自动合并 |
| R5 | **评测配置五元组**（Target/Dataset/Exec/Judgment/Evidence）：判据公式 `corpus/eval/EVAL-{AN-01,LY-01,JG-01}.yaml`＋合同配方＋判定求值器（AXIOMS §2.3.1；46＋31 条机械验） | 概念级对应物：witness（判值设备＋夹具）、pcm（法源预测 vs 铁鸟实测偏差）、kernel-vectors（对照向量）——**但「评测合同」作为形式模型（五元组形状进公式、来源约束进谓词、层域唯一三面对表）无对应物** | ❌ 建议。落位建议：witness/pcm 面扩展（给标准任务集立合同判据），或新册「评测合同」；三条判据公式可经 `py/intake.py` 通道入册 |

### 2.4 输入面层（4 条）

| # | 预研件条目 | 本仓对应物 | 判 |
|---|---|---|---|
| V1 | V=π(L)：投影路 vs fold 全史路逐字段相等（acceptance A6） | **THM-02** 增量即全量（两条路算出同一状态）——同族「短路＝全算」性质，对象不同（潮汐增量 vs 账本投影） | ✅（概）未机械核。建议：若迁移 π 面，可在 tide 册补 `view(L) = fold_view(L)` 一条 |
| V2 | π 确定性：同 L 两次投影同 view_hash（acceptance A7） | generated/ 重渲确定性＋真机对表门双跑确定性 | ✅（概）未机械核 |
| V3 | 只投影 active（lifecycle 三值／四值：active/deprecated/deleted/superseded；WIRING A6＋v0.7） | **无 lifecycle 公式面**。本仓换代走 rebases（`core/law/rebases/` 9 件，裁定档）＋RT-05 新鲜（材料改版→公式陈旧）——**公式册里没有「旧版退出视图」的公式** | ❌ 建议。落位建议：rebases 已承担同职（换版即重签），若要公式化可在 tide 册补一条 `superseded(x) → x ∉ active_view`；增量小 |
| V4 | 反证只以引用出现：V ∋ counter_ref(e)，不含正文（AXIOMS §2.4） | **EVI-03** 状态只存引用（`evidence(state(x)) ⊆ refs(x)`）；反证概念以 EVI-01 的 fail 值承接 | ✅ 已确定（形异：本仓无「反证」专名，负证据＝fail 判值） |

### 2.5 控制层（3 条）

| # | 预研件条目 | 本仓对应物 | 判 |
|---|---|---|---|
| G1 | δ 是偏函数：Γ≠pass 的转移「不在定义域内」（acceptance A8） | **GRA-04** 锁死无环（cycle→reject）＋**GRA-12** 判退（reject ≡ rollback，转移不落账）＋NPL-03/12/13（自动判不了退人） | ✅（概）未机械核。「非法转移不发生」的本义两边同；「偏函数定义域」这套表述本身未入册 |
| G2 | **Γ 五 γ 合取**（γ_struct∧γ_ref∧γ_unique∧γ_sem∧γ_evid）＋三道门分组实现（G1/G2/G6）（AXIOMS §2.5；acceptance A9a–e） | 无 Γ 公式。原则面同构：AX-CANON-SUBSET（可判定／不可判定分档）＋20 道门全 fail-closed＋intake「能不能入册」判定＋NPL 机械拒／疑似退人 | ❌ 建议。这是预研件的**门控实现架构**，不是领域不变量；本仓对应原则已有执法面。落位建议（若迁）：把「判据分组表」（常态合取 vs 场景判据）作为 law 数据件（如 `gate-criteria.toml`），不建议入公式册 |
| G3 | 场景判据不进常态合取（A9b6）＋合取不是投票、处置取最硬档（A9f–h） | 无直接对应（本仓门是每道独立红绿，无合取器） | ❌ 建议。随 G2 同批考虑；`py/gates.py` 总门「任一红即红」已是「不是投票」的粗粒度同构 |

### 2.6 验证层（1 条）

| # | 预研件条目 | 本仓对应物 | 判 |
|---|---|---|---|
| EV1 | 证据独立：E 三值、producer∉{owner,executor}、状态只存引用（AXIOMS §2.6；acceptance A10） | **EVI-01/02/03/04**（`core/mathematical-model/evidence.toml`）——头注自证来历＝预研件 §2.6，已迁过一轮；夹具 `py/witness/EVI-*.toml` | ✅★ 已确定＋**机械核**：预研件原文 `ev(x,claim)=pass ∨ fail ∨ unknown` probe **L1 逐字命中 EVI-01**（§六）。本仓更强：入了公式册＋见证夹具＋coverage 门 |

### 2.7 呈现派生面（5 条）

| # | 预研件条目 | 本仓对应物 | 判 |
|---|---|---|---|
| D1 | D 确定：同输入两次出同一份 Doc（acceptance A16） | generated/ 随批重渲确定性＋真机对表门双跑 | ✅ 已确定 |
| D2 | D 不回流：无文档事件、不进状态、不改 view_hash（A17） | generated 勿手改、手改即门红（自报门＋视图门）；代码不写账 | ✅ 已确定 |
| D3 | D 不编造：缺格显式标缺（A18） | **RT-03** 无走私（人话里的词要么矿里有要么公式里有）＋view-template 槽位渲染 | ✅ 已确定（形异：本仓以词表闭包防编造，预研件以缺格标记防编造，同一条纪律两面） |
| D4 | 人话不进 view_hash（A19） | **AX-GLOSS**：`hash(pair(Phi,G)) = hash(Phi)`（`core/law/axioms/AX-GLOSS.toml`） | ✅★ 已确定。本仓更强：公理级（预研件是 A19 工程验收） |
| D5 | 人话是派生量：不落库、实时算 stale（A20） | **GRA-13** 陈旧即版本不等＋**THM-03** 失败的潮无痕（`stale.value = derived(gloss, version)`） | ✅ 已确定 |

### 2.8 层间连接（2 条）

| # | 预研件条目 | 本仓对应物 | 判 |
|---|---|---|---|
| L1 | 无反向映射：不存倒表、dependents 实时算（acceptance A13） | **GRA-03** 不存倒表（`¬∃r. stored(r) ∧ reverse(r,G)`） | ✅ 已确定（直接等价） |
| L2 | 状态不存门控规则（A13） | 两根结构红线：判据住法源侧数据件、代码只求值、执法不自立判据（`AGENTS.md` 五条红线第一条） | ✅ 已确定 |

### 2.9 设备层（4 条）

| # | 预研件条目 | 本仓对应物 | 判 |
|---|---|---|---|
| C1 | 组件是设备复合＋每次调用记账（acceptance A11；ONT 层） | **ONT-03** 总台独拼＋**ONT-10** 组件三件齐＋**ONT-22** 执行必入账＋**AGT-03** 每步必入账 | ✅ 已确定 |
| C2 | 确定性传播 δ(C)=pure ⟺ ∀i δ(dᵢ)=pure；anchored 输出带 anchor（A12；WIRING D4 **预研件自身未验**） | **THM-04** 纯性传播（`pure(C) ⟺ ∀d∈devices(C) → pure(d)`）＋eye-policy 角色二分（定排者必须确定性、提名者允许锚定非确定，录音可回放 `generated/model/eye-recordings/`，`core/law/eye-policy.toml`） | ✅★ 已确定。本仓更强：预研件 D4 连标记字段都没有，本仓有公式＋见证＋铭牌＋录音四件套。anchor=(model,prompt_hash,snapshot) ≈ 眼窝铭牌哈希＋响应哈希 |
| C3 | 外部库只做交叉验证不做源（WIRING C1 裁定：外部库走适配器进正常注册，记 library_version） | eye-socket 角色二分（`py/probe.py` 眼睛清单：定排者恰一只且必确定；eye-llm-judge 只是提名者、缺席不瘫）——同构：外部模型只提名不定案 | ✅（概）未机械核。外部数学库交叉验证面本仓暂无消费者（预研件 `src/external/crosscheck.py` 也只是 stub 样本） |
| C4 | 记号表／语法版本化：映射表独立版本化、改表触发重算（WIRING C3 裁定） | SIM_NAMEPLATE 换装口径（换实现＝换铭牌哈希＝签核包自动对表）＋model@内容哈希头＋`core/law/signature.toml` 符号表派生面对表（symbols 门） | ✅（概）未机械核 |

### 2.10 潮汐（2 条）

| # | 预研件条目 | 本仓对应物 | 判 |
|---|---|---|---|
| T1 | Tide 事务性闭包重算：全成或全退、旧证据标 stale（AXIOMS §5；acceptance A14＝**预研件差量 D1 未实现**） | **TID-01/05/06/14**（Affect=闭包；闭合三条件；全成或全退）＋**THM-01/02/03**＋`py/tide_poc.py` 实装＋自检门 | ✅★ 已确定。**本仓远强：预研件这条自己没做出来，本仓是法源＋执法＋Rust 真机三面齐** |
| T2 | 依赖边正向存储（A14） | **GRA-01** 三族一张图＋GRA-03 | ✅ 已确定 |

### 2.11 意图层（5 条）

| # | 预研件条目 | 本仓对应物 | 判 |
|---|---|---|---|
| I1 | 十三件 M'' 数学（I′…Ev 十原语三导出；AXIOMS §6 抄录 v5，预研件**零载体**只留索引） | **intent.toml INT-01～17**（`core/mathematical-model/intent.toml`）：滤波三行（INT-09/11/12）、π₀ 混地板（INT-13）、失配/回退尺（INT-14/15/16）、B3 回退闸（INT-03）、B7 问策划算（INT-04）、C2 弥散标记（INT-05）、C1″ 轨迹等价（INT-06）、B5 上界（INT-01）、B4 覆盖缺失（INT-02）、P9 有限形（INT-17）；v5 已锚为法源（RUL intent-dock-1） | ✅★ 已确定。**法源在本仓不在预研件**；Φ/π₀/T·U/P9 全量精细版候语法升级批（intent-dock-1 §五在案） |
| I2 | 分层纪律：识别实现不在公理仓、可执行件另置（acceptance A15a） | **intent-chain v0**（`py/intent_chain.py`：predict/normalizer/update/jump 逐式实现 INT-09~12，夹具即单测）＋参数件 `core/law/intent-chain-params.toml`（三档来源纪律）＋第 20 道门 | ✅ 已确定 |
| I3 | 意图事件族 intent.*（acceptance A15b＝预研件已知差量） | **无 intent.* 事件族、无意图假设账本**。现有：material-events（材料处置账）＋intent-chain 中间量走 stderr 不入账 | ❌ 已确定。落位建议：intent-chain v1 立意图假设事件族（与 I5 的 IntentHypothesis 同批） |
| I4 | B8 一切迁移与 κ 变更入账可重放（acceptance A15c＝预研件已知差量） | κ 在公式里（INT-03 `intent.theta(intent.kappa)`）但**κ 变更无入账落点**；最接近的机制＝参数件改值即换指纹走修订链 | ❌ 已确定。落位建议：intent-chain v1 补 κ 值声明进参数件指纹（已有机制可承接）＋迁移事件入 material-events |
| I5 | **判同（≡）与收纳（⊑）分离**＋三关系＋IntentHypothesis 账本形＋ctx_version（`INTENT-EQUIV-DRAFT.md`＋`ctxcond/`，候立法） | ≡ 有 **INT-06**（轨迹等价）＋**INT-07**（判同双席位独立）；**⊑ 收纳偏序/预序、塌缩引理、IntentHypothesis schema、marginal_coverage_claim、延续/作废（supersede）、意图只有最新（降格档案）——全部无对应** | ❌（≡/⊑ 与账本形部分）＋⚠（ctx_version 部分，拆到 §三）。机械核：⊑ 蕴含式 probe parse=unsupported、零命中（§六）。落位建议：意图册第二批——草案 §六 自列 8–10 条候入册；语法升级案（intent-dock-1 §五）正好同批 |

---

## 三、同域冲突详表（1 处，已知最大合流点）

**π 视图投影层／上下文版本：预研件 `ctxcond/` vs 本仓 `core/law/context-kinds.toml`＋CTX 册＋runtime ctx@1。** 逐字段对：

| 字段 | 预研件口径（指针） | 本仓口径（指针） | 冲突判定 |
|---|---|---|---|
| **种类学** | ContextCard.kind ∈ **{C,T,H,K}** 四元——来自 P(I\|U,C,T,H,K) 条件位（`ctxcond/SPEC-CTX-VERSION.md` §2.1；`MAPPING-THREE-LAYERS.md` §三 μ1） | **14 工程种类**：charter/task/intent/tool-def/tool-result/skill/project-rule/repo-map/snippet/history/memory/handoff-shared/progress-doc/intent-history（`core/law/context-kinds.toml`） | **两套正交分类学**。粗映射：T↔task+intent；H↔history+intent-history+progress-doc；K↔memory+charter+project-rule；C↔无直配（repo-map 最近）。**待决策**：立映射表（把 μ1 扩成本仓数据件）还是双轨并存 |
| **版本指纹定义** | `ctx_version = "cv1:"+sha256(仪器 canonical_json ∥ 消费卡集 canonical_json)[:16]`（SPEC-CTX-VERSION §二） | `CTX-04: ctx_version(a,t) = hash(canonical(ctx(a,t)))`（`context.toml`；装配后整上下文规范形哈希） | **三个分叉待裁**：①仪器钉在不在指纹里（预研件在；本仓不在）；②**消费面 vs 装配面**（预研件 V7：未进仪器输入的卡不入指纹；本仓算的是装配结果全体）；③截 16 hex vs 全长哈希（预研件自列候裁点 §六.1） |
| **仪器身份** | InstrumentPin{model_sha, thresholds_sha, prompt_template_sha, instrument_name}（SPEC-CTX-VERSION §2.2） | ctx 侧无；但眼窝侧有同构零件——铭牌哈希（`sim:`/`np:` 前缀，`core/law/eye-policy.toml`＋`py/probe.py` 眼睛清单） | 本仓**有零件可承接**（铭牌＝仪器钉），但未接进 ctx_version。**建议**：裁定后以铭牌机制承接 InstrumentPin，不另立一套 |
| **版本变更触发** | V2 仅「消费卡集变或仪器变」触发；V5 H 追加性变更＝延续（须显式声明）；V6 C/K/T 非追加变更＝作废重判；V8 溯及力为零（SPEC-CTX-VERSION §三） | CTX-12 陈旧传播（小节一变上下文即陈旧）＋GRA-13 版本不等＝陈旧；无「延续/作废」事件 | 对象不同（意图假设 vs 上下文小节），口径互补不顶牛；「延续/作废」是净增量（归 I5） |
| **旧版本处置** | V4 意图只有最新：旧 ctx_version 下假设自动降格档案、永不进消费面（用户终裁裁三，VERDICTS） | 无对应（无假设账本） | 净增量，随 I3/I5 入意图册 |
| **预算／丢弃／指针** | 无 | **CTX-02/03/14/16**：预算双面（不可越＋须声明）、丢弃留痕、单元预算超限转指针＋intent-history count_cap=12 | **本仓更强**，预研件无此面 |
| **交接** | 无 | CTX-07 交接不扩权＋CTX-13 交接声明显式＋AGT-05 委派不扩权 | 本仓独有 |
| **入选依据／追溯** | 卡带 origin{source,ref}（sia-form/user/archive/probe） | CTX-05 入选有据（可解查询）＋CTX-11 装配服务意图 | 两边各有：预研件管「卡从哪来」，本仓管「凭什么进」——可并（origin 进 kinds 注册表的 source 列已有同名列） |

**冲突小结（待用户拍板的三件事）**：①kind 体系合流方式（映射表 or 双轨）；②ctx_version 定义合流（仪器钉入不入指纹、消费面口径采不采、截长）；③InstrumentPin 是否以眼窝铭牌机制承接。裁定前两边各自照旧，不互相冒名。

---

## 四、增量资产盘点（非公理但有迁移价值）

| 资产（指针） | 一行去向建议 |
|---|---|
| `ctxcond/SPEC-CTX-VERSION.md`（V1–V8 执法条款＋派生算法） | 裁定后并入 `context.toml` 修订链（context-kinds@3）或意图册；先过 §三冲突裁定 |
| `ctxcond/INTENT-HYPOTHESIS.schema.json`（13 必填字段＋三条条件校验，已冻结候裁） | 意图册第二批的账本层载体（I5）——marginal_coverage_claim／supersede／confirmation_evidence 字段设计可直接采 |
| `ctxcond/MAPPING-THREE-LAYERS.md`（语义层→本体层→账本层 μ1/μ2 映射表） | 本仓 docs 收编为导出面，或随意图册第二批入册；μ1 冲突记档（T⊆K 收边）呈 INTENT-MODEL 主人裁 |
| `ctxcond/RISK-TIER-TABLE-V0.md`＋`WORKORDER-CTX-FROZEN.md`＋`EXAM/GOLD-SHEET/ANCHOR-VERIFY/DRAFT-PROBE` 四件 | 考卷面候补（coverage 门要求铭牌有考卷）或冷档归档，不承重 |
| `corpus/eval/`（EVAL-AN/LY/JG 三判据＋eval_contract＋judgment_evaluator 配方＋`src/checks`/`src/judgment` 两设备） | 评测合同模型入本仓：判据公式走 intake 通道、合同形状进 law 数据件、两设备对照 witness/pcm 面（见 R5） |
| `corpus/architecture/ARCH-*.yaml` 36 条语料 | `core/mathematical-model/_material/claims.toml` 候补（材料锚），逐条核后再入 |
| `redblue-intent/`（RED-REPORT 23 击＋VERDICTS R1–R19＋用户终裁三则＋判据冻结件） | 双价值：①方法论——攻防判例对应本仓红线「每检查有反例」，可作负例库范本；②实体——裁一~裁三与 R4/R8b 直接喂 §三裁定与意图册第二批 |
| `WIRING_BATCH.md` 差量 29 条 | D1 潮汐＝本仓已有（可闭）；D2 记号演进＝铭牌/指纹已有；D3 重人回写＝签核包流已有；D4＝THM-04 已有；**D5/D6 意图层接口面与词册→intent-chain v1 批**；A/B/C 组已落地件两边均有对应，无增量 |
| `EVAL_MODEL.md`、`INTENT-EQUIV-DRAFT.md` 散文 | 说明文不承重：前者归 docs 参照；后者 §六 自列 8–10 条候入册清单，是意图册第二批的主料 |

---

## 五、迁移优先级建议（未覆盖 8 条＋冲突 1 处，按序）

| 序 | 项 | 理由 | 决策属性 |
|---|---|---|---|
| **P0** | **ctx_version 同域冲突裁定**（§三） | 已知最大合流点；裁定不了，后面意图账本（I3/I5）的版本字段无从落 | **待决策**（用户拍板三件事） |
| **P1** | ≡/⊑ 判同收纳分离＋IntentHypothesis（I5 主体） | 意图层候立法已自列 8–10 条；红蓝 22 中修订（R1/R2/R5/R16）已冻结候裁；语法升级案（intent-dock-1 §五）正好同批承接 | 待决策（入册范围） |
| **P2** | intent 事件族＋B8 κ/迁移入账（I3/I4） | intent-chain v1 的自然增量；κ 承接机制（参数件指纹）现成 | 建议 |
| **P3** | Γ 五 γ 合取＋场景判据隔离（G2/G3） | 建议弱化为 law 数据件（判据分组表），不入公式册——本仓门禁原则已覆盖其本义 | 建议（亦可裁定不迁） |
| **P4** | lifecycle 公式面（V3） | rebases 已承担同职，公式化增量小 | 建议（低） |
| **P5** | 评测合同五元组（R5） | witness/pcm 面扩展；独立小批可先行 | 建议 |
| **P6** | fold 幺半群同态三律（S2） | 数学完备性；AX-APPEND 已撑结构面，工程价值最低 | 建议（低） |

---

## 六、机械核记录（probe 实跑，2026-10-24，SIH_EYE_OFFLINE=1）

| 探针表达式 | 结果 | 结论 |
|---|---|---|
| `ev(x, claim) = pass ∨ ev(x, claim) = fail ∨ ev(x, claim) = unknown`（预研件 §2.6 译写） | parse=alpha_normalized，**L1 逐字命中 EVI-01**；L4 族命中 EVI-02/03/04、CTX-09、AGT-03 | 证据三值公式两边逐字等价——**已覆盖（机械证实）** |
| `fold(L1 · L2) = fold(L1) * fold(L2)` 与 `fold(append(L1, L2)) = fold(L1) ⋆ fold(L2)`（§2.2 两种译写） | parse=unsupported；L1–L4 全空；L5 近邻最高分仅 0.008（INT-15，无关） | 幺半群同态律全册无对应——**未覆盖（机械证实缺失）** |
| `phi1 ⊨ phi2 ∧ ¬(phi2 ⊨ phi1) → subsumes(phi1, phi2)`（⊑ 收纳译写） | parse=unsupported；L1/L4 全空 | 收纳偏序/预序无对应——**未覆盖（机械证实缺失）** |
| `V = π(L)` | L1 空 | π 投影公式无逐字对应（V1 判概念级） |
| 附注 | probe 只索引模型书（8 册），公理册（core/law/axioms/）不在其语料内——AX-GLOSS 等公理的对应以直接读文件为准（本报告 §2.7 D4） | 口径说明 |

---

## 七、读不透与未核实清单（如实）

- 预研件 `ctxcond/probe_run.py`＋三个 ndjson/json 数据件：只读了 schema 与规则件，**探针实测数据未逐条核**（不影响公理对表）。
- 本仓 `rust/` 真机内核、`runtime/`（他窗在制）：只依 AGENTS.md 与裁定指针记录，未读源码——涉及条目（E2/C2/T1）的「本仓更强」判断依据是法源件＋门清单＋裁定文，**未下到 Rust 代码级核实**。
- 预研件 `recipes/` 十件配方：只抽样读了文件名与 WIRING_BATCH 引述，未逐件开箱。

（完）
