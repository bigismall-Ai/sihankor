# 锚点链设计——数学模型驱动 LLM 运行时框架 · 第 2–6 项设计稿

> **设计稿·待用户确认，非定稿；承接 ANCHOR-GAP-ANALYSIS.md（第 1 步盘点，已确认「盘点可信，骨架没问题」）。**
> 覆盖：二 概念模型与形式定义（先映射表后候选）；三 技术路线（复用/新增标注）；四 阶段 0–5 路线图；五 风险与对策；六 待决策清单。
> 四条拍板已生效并全文贯彻：拍板 1（执行平面＝代码域但写成可替换 Executor 接口）、拍板 2（判同与提案生成两条不可信通道同一收口）、拍板 3（先行系统按概念参照系处理，不作实证）、拍板 4（约束优化目标＋四条度量口径）。
> 方法纪律沿用盘点稿：断言带文件指针；全文标【已确定】（有文件证据）／【建议】（设计判断）／【待决策】（需用户拍板）；中文大白话，术语首现带人话解释；不编造。

---

## 二 概念模型与形式定义

> **本节定位（用户原话写死）：第 2 项不是从零设计，而是给已有散落构件做映射和上位抽象。**底座已有一台跑得动的确定性机器（门、网关、账本、证据、意图链）；本节做的事是给这台机器的零件找到锚点五元组里的位置，再补上底座没有的那几块（边级契约、统一三值判定、外环校准）。

### 2.1 总概念图（一句话版）

**【建议】**目标运行时一句话：两条不可信输入通道（判同通道、提案生成通道——「不可信」人话：LLM 说的都不算数，只当线索）吐出「候选对象＋证据草案」（「草案」人话：自己带来的证明材料未经核实）→ 确定性内环沿锚点链逐边查类型、查契约、查证据 → 三值判定 D（收下／退回／隔离）→ 收下的进 Executor（执行器抽象，当前只挂「改代码／跑测试／提交」一域）→ 观测全进账本 → 外环拿账本数据按四条口径算 Pareto 前沿（「Pareto 前沿」人话：几个都没法同时更好的方案排成一条线，由人挑点）→ 人拍板的参数走修订链落盘 → 反馈到内环输入侧。外环全程碰不到判定语义。

### 2.2 映射表：现有构件 → 锚点五元组位置（工单 A 交付）

锚点 A_i=(τ_i, S_i, φ_i, ε_i, θ_i)（人话：每个链条节点带五个字段——能跟谁连、说什么事、怎么判、拿什么证、哪些数可调）。逐元指到底座文件：

**τ（类型·决定可连接性）**

| 构件 | 指针 | 复用判定 |
|---|---|---|
| 口型 sig(i)=(In(i),Out(i))，基础件带口 | ONT-01（core/mathematical-model/layer-boundary.toml L15-19） | 复用，即 τ 的 in/out 排序 |
| 口对不上不接；桥即基础件 | ONT-04/05（同文件 L36-47） | 复用，即 τ 的连接判据 |
| 铭牌三格 (sig,spec,prov) | NPL-01（core/mathematical-model/nameplate-registry.toml L10-14）；实例 core/law/device-plates.toml（15 张） | 复用，即锚点的登记形态 |
| 口型执法「类型字面相等才接」 | py/ironbird/gateway.py 文档串 L10（执法 ONT-04） | 复用，τ 检查的现成执法面 |
| 上下文种类注册表（13 种小节类型） | core/law/context-kinds.toml；CTX-15（context.toml L108-114） | 复用，上下文域的 τ |
| 意图×状态有限格 | py/intent_chain.py L266-269（intents={same,different}×states={U,C}） | 复用，意图域的 τ（现为二值，泛化位在册 INT 前缀） |

**S（语义域与公理）**

| 构件 | 指针 | 复用判定 |
|---|---|---|
| 九公理带 Lean 证书 | core/law/axioms/（AX-ALPHA/APPEND/CANON-SUBSET/HASH/LEX/PAIRING/REP/GLOSS/ORPHAN-DEMO） | 复用，S 的公理面 |
| 每条公式带 axiom_context 指针 | 各册 schema 行（如 layer-boundary.toml L9-10）；tide_poc 加载即验 | 复用，锚点级「局部公理集」的弱先例——升格为锚点字段即得 S |
| 词册 34 词条＋符号表 | core/law/terms.toml；core/law/signature.toml（2533 行） | 复用，S 的词汇面 |
| 八本模型书分域 | core/mathematical-model/*.toml（8 本 135 条） | 复用，S 的分域先例 |

**φ（确定性 fail-closed 判定算子）**

| 构件 | 指针 | 复用判定 |
|---|---|---|
| 20 道门（全确定性 fail-closed） | py/gates.py GATES 表 L57-78；sihankor/AGENTS.md L7「缺件即红，不跳过不默认」 | 复用，φ 的仓级总集 |
| 解析器/α 规范形/身份派生/潮汐判定 | py/tide_poc.py（1323 行；TID-05/06/10/11/12 求值） | 复用，φ 的路径级判定内核 |
| 有限赋值求值（缺项即红，不默认真） | py/witness.py L13-18 | 复用，φ 的谓词求值器 |
| 意图链 Φ 四函数（精确有理、夹具即单测） | py/intent_chain.py L66-97（INT-09..12 逐式） | 复用，φ 的概率侧算子（有理域确定性） |
| 运行时网关（唯一副作用点执法） | engine/runtime/sihruntime/tools.py L1-15 | 复用，φ 的执行前闸 |
| 五层近邻漏斗（只列不判） | py/probe.py L9「本件不是闸，不拦任何东西」 | 复用，φ 的导航辅助（明确不是判定） |

**ε（证据）**

| 构件 | 指针 | 复用判定 |
|---|---|---|
| 证据族四条（三值、不自证、只存引用、验收吃证据） | EVI-01..04（core/mathematical-model/evidence.toml L13-41） | 复用，ε 的法源骨架 |
| 独立复算件 independent_verifier | py/ironbird/evidence.py；铭牌在册（core/law/device-plates.toml） | 复用，ε 的生产执法面 |
| 签核包六件套（含 RT 四检、近邻节） | py/signoff.py build_packet（RUL signoff-packet/probe-layers，BACKLOG.md L23/L26） | 复用，ε 的打包形态 |
| 材料断言册 142 条 | core/mathematical-model/_material/claims.toml | 复用，ε 的断言登记 |
| Lean 证明证书 | py/certificates.py＋core/law/axioms/*.lean（certificates 门「只进 CI 不进运行时」） | 复用，ε 的 proof 型现成实例 |
| 锚定录音面（响应哈希、漂移即红） | core/law/eye-policy.toml [llm]；generated/model/eye-recordings（BACKLOG.md L29） | 复用，ε 的 trace 型现成实例 |
| PCM 偏差报告（预测 vs 实测） | py/ironbird/pcm.py（gates 第十四道门） | 复用，ε 的 stat 型雏形＋观测面 |

**θ（可校准参数）**

| 构件 | 指针 | 复用判定 |
|---|---|---|
| 参数三档来源纪律＋改值换指纹走修订链 | core/law/intent-chain-params.toml L1-4（tower-scored/hand-authored/uniform-v0） | 复用，θ 治理的直接先例 |
| 眼睛配方（预算、top_m、floor 实测校准值） | core/law/eye-policy.toml [llm]/[c7] L23-43 | 复用 |
| 近邻触发参数（hot_topk/floor_sim，候校准） | core/law/signoff-policy.toml [neighbors]（BACKLOG.md L62-64） | 复用 |
| 种类预算值（标 uncalibrated-v1） | core/law/context-kinds.toml | 复用 |
| 政策修订链 [[superseded]]（冻结历史口径不追改） | signoff-policy.toml L1-8；eye-policy.toml L46-48 | 复用，θ 的版本化机制 |

**链条/图、判定 D、双环、执行平面、两条输入通道（五元组之外的框架概念）**

| 框架概念 | 底座构件 | 指针 | 复用判定 |
|---|---|---|---|
| 链条＝锚点图上路径 | 三族一张图 DAG；波及面=正向闭包；无环强制 | GRA-01/04、TID-01（tide-transaction.toml L16-49、L82-88） | 复用 |
| 逐边判定内核 | 涨落两趟逐边回执、闭合三条件、全成或全退 | TID-03/04/05/06/10/11/12（同文件 L97-171） | 复用 |
| 判定 D | 潮汐 commit/rollback（GRA-12）；证据 pass/fail/unknown（EVI-01）；处置 auto/packet/ruling（signoff-policy.toml L14）；近邻处置 distinct/withdraw/escalate（BACKLOG.md L26） | 三套三值散落 | 复用素材；统一 D 原语**新增**（见 3.4） |
| 内环 | 门＋网关＋潮汐（全确定性、双跑逐字节一致——ROADMAP.md D7/D10 验收行） | py/gates.py、engine/runtime/sihruntime/tools.py、py/tide_poc.py | 复用，内环本体已在 |
| 外环雏形 | 修订链＋冻结考题组＋录音对表＋预注册实验＋PCM | eye-policy.toml L16-17；experiments/exp-runtime-ab/PREREG-C4.md §〇 | 复用机制；校准回路**新增**（见 3.7） |
| 执行平面（代码域） | runtime 全套：engine（事件溯源）＋gateway（唯一副作用点）＋devices（铭牌）＋policy（工牌/计划）＋cli（run/forms/approve/replay/rollback） | runtime/sihruntime/；runtime/README.md §目录 L95-120 | 复用；Executor 抽象**新增薄层**（见 3.5） |
| 铁鸟对照执行 | 七件设备＋两件组件＋网关独拼＋PCM | py/ironbird/（gateway.py 文档串 L4-20 列执法条款） | 复用，Executor 的地面对照台 |
| 判同通道（不可信输入一） | 意图链 v0＋判同塔（强依赖、缺席即红） | py/intent_chain.py L14「链对塔强依赖，缺席即红不降级」 | 复用；出口收口**新增** |
| 提案生成通道（不可信输入二）底座先例 | 入库通道（草稿→干跑→判定入册）；脚手架（一句话规格→五件待签草稿，resolved=false 待签语义，人签走正门四步） | py/intake.py L2-26；py/scaffold.py L10-29 | 复用通道骨架与待签语义；LLM 上游**新增**（见 3.2） |
| 观测面 | 哈希链账本（append-only、无时间戳无随机）＋fold 现算状态 | runtime/sihruntime/ledger.py；py/tide_poc.py（append_event/verify_chain） | 复用 |

### 2.3 形式定义草案（轻量，待本节确认后细化入册）

**【建议·草案】**以下定义全部走「最小条款」口径——每条只立运行必需的语义，细化条款随阶段逐批入册（防过早锁死，见风险 2）。

- **锚点**：A = (τ, S, φ, ε, θ)。τ＝口型排序对＋域签（复用 ONT-01 的 In/Out 制）；S＝公理上下文子集＋词册域（升格现有 axiom_context）；φ＝确定性可终止 fail-closed 判定算子（复用门/求值器/Φ 四函数的抽象）；ε＝分型证据引用集（见 E2 候选）；θ＝该锚点可校准参数子集（修订链承载）。
- **链条**：L＝锚点有向无环图上的路径（复用 GRA-01/04 的图与无环强制）。边 e=(A_i, A_j, pre, post)：pre/post 为谓词级前置/后置契约——**这是底座唯一没有的图元素**（现 ONT-04 只查口型字面相等，py/ironbird/gateway.py L10），新增立法一条。
- **判定内核**：K(L)＝沿 L 逐边求值 τ 连接性 ∧ pre/post 契约 ∧ φ 判定 ∧ ε 证据核验（复用 TID-10/11/12 逐边检查的结构），任一边拒绝即整体不进执行（复用 TID-06 全成或全退）。输出 D(L)∈{accept, reject, quarantine}。quarantine＝带复核条件与过期时限的隔离态（先例：GRA-13 陈旧即版本不等、CTX-12 陈旧传播——「会过期」在底座是算出来的派生量，隔离态沿用此口径）。
- **双环**：内环不可学习（＝现「执法不自立判据」的制度化表述，sihankor/AGENTS.md §两根结构 L11）；外环＝度量(账本)→Pareto 前沿→人拍板→θ 修订链→内环输入侧。外环不得改 φ/ε/D 语义、不得伪造 ε、不得绕过 D——对应底座「判据住法源侧数据件，代码只求值」（同指针）。
- **目标函数（拍板 4 落形）**：不做 λ 加权和。形式：在约束「接受后故障率 F ≤ F_max」「人工成本 c_h ≤ 预算」下最小化机器验证成本向量 c_m；或直接呈现 Pareto 前沿由人拍板取舍点。度量口径四条（照拍板原文落形）：
  1. 故障率 F＝被接受后的观测故障数 ÷ **被接受数**（分母不是总候选数）；单列子项 F_manual＝人工放行导致的故障；故障的判定主体与证据来源**先立法后跑数**（见待决策 6）。
  2. 验证成本拆两量纲不合流：机器 c_m＝(tokens, 墙钟, 模型检查耗时)；人工 c_h＝(人签次数, 复核时长)。
  3. 纠正成本：人纠正机器为主（单位＝人签次数＋修正幅度）；机器纠正人少见、留位不展开。
  4. 三量纲（c_m、c_h、纠正成本）不合流为标量；接受率只作约束与参照指标，不进目标。

### 2.4 数学选型候选（各 2–3 个，不锁死——工单 A 要求）

**类型系统 τ 候选：**

- **T1 签名代数**（many-sorted algebra，人话：每个口子标一个「频道名」，同名才许接）。锚点 τ＝(in_sorts, out_sorts)。贴合度最高：ONT-01/04 就是它，铁鸟网关已在做「类型字面相等才接」（py/ironbird/gateway.py L10），tide_poc 解析器现成。缺点：表达不了细化约束（如「补丁必须过测试」这种条件）。
- **T2 细化类型**（refinement types，人话：类型自带条件 {x:T | P(x)}）。契约直接进类型。优点：契约与类型统一、表达力强。缺点：成员资格判定要跑 φ——类型检查与判定内核耦合，fail-closed 论证复杂化；底座无先例。
- **T3 行为类型**（会话类型/进程代数，人话：描述「谁先说话谁后干活」的协议类型）。优点：多代理协作场景强。缺点：对当前单链判定过重，底座零先例。
- 【建议】**T1 打底＋T2 的契约思想放边上不放类型里**：类型管粗连接（字面相等，复用现执法），谓词级 pre/post 契约挂在链的边上由判定内核求值——兼得两者而不引入耦合。T3 不取。

**判定算子 φ 候选：**

- **P1 一阶逻辑子集解释器**（现 tide_poc＋witness 的做法：解析器子集＋有限解释表，缺项即红）。在册、有夹具即单测、确定性已证（双跑门）。缺点：复杂推理弱（但对治理判定够用；概率侧已由意图链的精确有理补齐）。
- **P2 SMT 求解器**（可满足性模理论，人话：把契约交给自动定理机器判）。优点：自动推理强。缺点：外部依赖重；求解器版本须钉死否则确定性破功；「unknown」语义与 fail-closed 的对表要新立；与仓规「零私设、代码只求值」要新立对表纪律。
- **P3 守卫决策表**（guarded decision table，人话：一张「条件→动作」对照表）。优点：全数据件化、最简单、负例自证容易、天然三值。缺点：复杂契约要拆多条。
- 【建议】**P1 承载谓词求值（复用）＋P3 承载统一 D 判定内核（新增最小：一张判定表数据件）**；P2 不引入、留候选。

**证据证书 ε 候选：**

- **E1 内容寻址证据包**（现签核包六件套＋哈希引用）。账本执法已在。缺点：无类型学（证明与统计混装）。
- **E2 分型证据寄存器**（typed evidence registry）：ε.kind∈{proof, check, trace, stat}（证明/检查/轨迹/统计证书），各型自带验证谓词与过期语义。优点：治理四档直接好挂（proof/check→「机器已验证」；stat→「仅统计证据」；assumption 位→「依赖未证明假设」）；改动面小（在 EVI-01..04 上扩一条公式＋事件字段扩员）。底座四型皆有现成实例：Lean 证书＝proof、门红绿＝check、录音面＝trace、PCM 报告＝stat（指针见 2.2 表）。
- **E3 密码学可验证证书**（proof-carrying code／签名链）。最强不可抵赖。缺点：底座自认「审批是记名，不是密码学签名」（runtime/README.md §限度 L157），一步到位过重。
- 【建议】**E1＋E2 组合**（账本骨架复用、分型字段新增）；E3 远期。

**θ 治理候选：**

- **H1 参数文件＋修订链**（现三档来源纪律，intent-chain-params.toml L1-4）。
- **H2 约束优化校准器**（外环工具：吃账本、按四条口径出度量与 Pareto 前沿、产参数候选值）。
- 【建议】**H1 承载落盘（人拍板），H2 只产候选值**——「飞轮只提名不裁决」。这与底座眼睛插座的角色二分严格同构：定排者必须确定性、提名者可非确定但只进热集须人处置（core/law/eye-policy.toml L12-13「ranker 恰一只在役必须确定性……nominator 允许锚定」）——该同构是外环设计的现成法源锚点。

---

## 三 技术路线（每个选择标「复用底座已有」或「新增」；新增给最小实现方案）

**3.1 锚点代数层**｜复用：tide_poc 解析器/身份派生、NPL 铭牌机制、intake 通道、词册/符号/夹具流水线。新增：锚点条款入册（落位待决策 1）＋锚点注册时的 τ/S 字段机械抽取（最小实现：scaffold.py 已机械推 sig 的路子，L14「sig 按 --in/--out 机械推」，照搬到锚点注册门）。

**3.2 两条不可信输入通道统一收口（拍板 2）**｜复用：判同通道＝intent_chain.py 全套原样（塔强依赖、缺席即红）；提案生成通道骨架＝intake 干跑/写回闸＋scaffold 的 resolved=false 待签草稿语义（py/scaffold.py L12「生成物全部 resolved=false 语义＝待签草稿……人点头才落正」）。新增：(a) LLM 提案上游——LLM 只能产「一句话规格＋候选对象＋证据草案」，落 drafts/（已 gitignore，scaffold.py L12 先例），永不出现在正册；(b) 收口立法一条（AGT 风格）：「不可信通道出口必为候选对象＋证据草案，不得直触执行平面」——执法挂网关（AGT-02 工具必在铭牌的同款拦截，engine/runtime/sihruntime/tools.py L56-60）。判同通道出口同样包装成候选对象（judgment 卡即候选，py/intent_chain.py L352-353 card 结构）。

**3.3 边级契约**｜新增一条公式（ONT-04 的谓词化扩展：连接不只口型相等，还须 pre 谓词在源端成立、post 谓词由判定内核复算）。复用：witness 有限赋值求值器求 pre/post（py/witness.py L13-18）。最小实现：契约谓词写进锚点 spec（NPL-01 三格的 spec 格内），判定内核逐边调 witness。

**3.4 统一判定 D 与隔离区**｜新增：判定表数据件（P3 形式，条件列→D 三值，全数据件化、负例自证）；quarantine 事件型（账本事件闭集扩员，走裁定——先例：RUL context-ledger 定事件形状、RUL preflight-screws 事件闭集五型→六型）。复用：三套现有三值（commit/rollback、pass/fail/unknown、auto/packet/ruling）映射进 D；隔离过期挂 GRA-13/CTX-12 的派生陈旧口径。最小实现：映射表＋判定表各一件数据件，gate.evaluated 事件带 D 值（engine/runtime/sihruntime/tools.py L269-275 已有 evaluate_gate 骨架，扩 verdict 集即得）。

**3.5 Executor 抽象（拍板 1）**｜复用：代码域执行全套＝runtime engine/gateway/devices/cli（investigate→apply→verify→commit 四步＋人签绑树哈希，runtime/README.md L54-59）；铁鸟为地面对照台。新增：Executor 接口薄层（落点待决策 5），接口面最小四操作：submit(候选/组件)、approve 流（复用 AGT-10 审批绑动作哈希）、rollback（复用 runtime 硬回滚）、observe（账本事件流）。当前唯一实现 CodeExecutor 直挂 runtime；**泛化位＝接口不硬编码**：新域能力只许以「新设备＋新铭牌＋新计划」形态从数据件进（NPL/ONT-15/ONT-17 先例），阶段后期泛化不得动内环——立法一条并给机械验收（阶段 5 的「内环零改动」diff 检查）。

**3.6 复现边界补全**｜复用：ledger 事件扩员模式（ctx@1 先例，ROADMAP D22）；录音面。新增：model.requested 事件加 model_version、sampling（temperature/seed/top_p）字段（现只带 ctx_hash/input_tokens，engine/runtime/sihruntime/tools.py L216-225）；服务端非确定性声明字段（determinism∈{byte-exact, contractual}）。最小实现：三字段＋replay --check 加一查。

**3.7 外环校准器**｜复用：PCM 双侧对照骨架（py/ironbird/pcm.py）、预注册纪律（PREREG-C4.md §〇 两段冻结）、修订链、check_c4.py 零 LLM 判卷模式（experiments/exp-runtime-ab/C4-RUNNER-CONTRACT.md §三）。新增：度量台账事件型（故障/成本三量纲分记，不合流）；校准工具（吃账本出 Pareto 报告，只提名不裁决——H2 候选）；故障判定主体立法（待决策 6）先行。

**3.8 治理四档接口**｜复用：view 模板机制（core/law/view-template.toml，章节与槽位全数据化）。新增：四档状态面（机器已验证＝proof/check 型证据齐；仅统计证据＝仅 stat 型；依赖未证明假设＝assumption 位，先例 AX-HASH「抗碰撞是密码学假设，不是定理」BACKLOG.md L89；残余风险接受＝escalate 人裁后放行，neighbor_escalated 先例 BACKLOG.md L26）。最小实现：签核包/判定卡加 evidence_kinds 摘要字段，view 模板加一节。

**3.9 Rust 对表**｜远期复用：双侧同批纪律先例（RUL rust-core-v1「语法扩展双侧同批纪律预立」ROADMAP.md D10）。锚点/契约语法若入册，Rust 面同步义务照旧——阶段 0 立法时预立双侧同批条款。

---

## 四 阶段 0–5 路线图

验收标准尽量挂底座现成的门与账（20 道门、identities.tsv 零指纹漂移、账本 replay、变异对照、负例自证——均为仓内现行验收手段，指针见盘点稿 §1.1）。

**阶段 0：锚点立法先行（先法后码，仓规）**
- 目标：锚点五元组、边级契约、统一 D 三值、证据分型、不可信通道收口五组最小条款入册。
- 交付物：新册或扩展册若干条公式＋词册/符号/见证夹具＋签核包（走 intake 通道，py/intake.py --write 自动产包）。
- 验收：gates 20 道门全绿；存量 identities.tsv 零指纹漂移（tide-poc 门 replay 对表）；每条新公式正反见证夹具齐（witness 门）；probe 先行查重（近邻处置事务，RUL probe-layers）。
- 风险：过度抽象过早锁死——对策：只立最小条款（2.3 草案口径），细化随阶段逐批入册。

**阶段 1：提案通道 MVP（先人喂草稿，后接 LLM）**
- 目标：「候选对象＋证据草案→机械收表」跑通；判同通道出口同款收口。
- 交付物：提案收口 CLI（注册进 cli-registry.toml）＋LLM 上游适配（providers 端口复用）＋负例夹具。
- 验收：负例三型必红（伪造证据草案、越权候选、直触执行）；intake --replay-all 扩展绿；新 CLI 进 gates 一道门（GATES 表扩行，py/gates.py L57-78 模式）。
- 风险：LLM 提示注入——对策：证据草案只是草案，内环 independent_verifier 复算（EVI-02 生产者不得自证先例）；录音面全留痕。

**阶段 2：统一判定内核与隔离区**
- 目标：D 判定表执法化；quarantine 带复核条件与过期。
- 交付物：判定表数据件＋事件闭集扩员裁定＋过期执法（挂 GRA-13 派生陈旧）。
- 验收：变异对照（篡改判定表必红，witness「夹具有牙」同款）；三套旧三值映射回归全绿；审计回放（红线审计模式，BACKLOG.md L26 先例）。
- 风险：隔离区变垃圾桶——对策：过期＋复核条件＋覆盖门孤儿扫描（AUD-02 结构孤儿先例）。

**阶段 3：Executor 抽象与执行平面收口**
- 目标：Executor 接口立法＋CodeExecutor 挂 runtime；复现边界字段补全。
- 交付物：接口条款（含「泛化不得动内环」）＋薄适配层＋model_version/sampling 入账。
- 验收：AGT-03 每步入账、AGT-10 人签、AGT-11 提交绑树全过（runtime 现行自测 20 例扩展）；replay --check 加复现一查；负例＝绕网关直调必红（AGT-02 拦截先例）。
- 风险：泛化走私——对策：接口立法＋机械验收「内环文件零改动」diff 检查（阶段 5 执行）。

**阶段 4：外环校准器与度量**
- 目标：四条度量口径落账；Pareto 报告；校准提名流。
- 交付物：度量台账事件型＋校准工具（只提名）＋预注册实验协议（C5，PREREG 两段冻结模式）。
- 验收：故障判定主体先行立法（待决策 6 拍板后入册）；判卷零 LLM（check_c4.py 模式）；参数落盘全走修订链人签；PCM 门扩偏差面。
- 风险：度量口径操纵——对策：分母锁「被接受数」＋单列 F_manual 子项＋接受率只作约束参照（拍板 4 落形，2.3 节）。

**阶段 5：治理四档与泛化位验证**
- 目标：四档接口上视图；Executor 第二域试点验证泛化位。
- 交付物：view 模板加四档节（view-template.toml 数据件改版走裁定）＋第二域驱动（建议文档域：誊写/transcriber 通道是现成最轻执行域，py/transcriber.py）。
- 验收：四档各挂可机械对表的证据来源；泛化试点 diff 检查＝内环与判定内核文件零改动；四档出现在总览视图（view --check 新鲜度门）。
- 风险：四档名不副实——对策：每档绑定 evidence_kinds 机械摘要，无对应证据即降档显示。

---

## 五 风险与对策

**R1（单列·拍板 3）：概念参照系被误当实证。**任务书所列六个先行系统（AIKernel、TPMN-PSL、VeriWeave Govern、Lumina、CSL-Core、CHASE）未在工作区或可验证公开来源中命中（盘点稿 §3.4 已录检索过程与零命中结论）。**本报告声明：不引用上述系统的任何内容、结构或数字作为实证依据；如需类比，只写概念角色，不写系统名和指标。**本设计的全部实证支撑来自底座文件指针；类比纪律的承重替代＝底座自有「公开锚点」制（工作区 AGENTS.md §六命名规矩：「凡自造新词，先找到公开谱系锚点才准入册」——本设计 2.4 节各候选均已给公开谱系锚：签名代数、细化类型、会话类型、SMT、决策表、proof-carrying code 等）。

**R2：锚点立法过早锁死。**公式入册即指纹冻结、在册 fact_id 拒覆写（TID-08 手写不上游；RUL dedup-and-replace「在册 fact_id 一律拒 FACT_ID_EXISTS」BACKLOG.md L9）。对策：阶段 0 只立最小条款，细化条款随阶段逐批入册；派生关系用 derived_from 挂现有公式（存量零漂移）。

**R3：LLM 通道注入与伪造。**对策：「草案不是证据」——内环独立复算（EVI-02 生产者不得自证，gateway.py L251-255 已执法）；LLM 产出永落 drafts/（resolved=false 语义）；录音面漂移即红（eye-policy 先例）。

**R4：quarantine 烂尾成垃圾桶。**对策：隔离必带复核条件与过期时限；过期即机械转 reject（GRA-13 派生陈旧口径）；覆盖门孤儿扫描盯存量（AUD-02）。

**R5：飞轮把目标学歪。**拍板 4 已拆掉 λ 加权和（约束式＋Pareto 人拍板）；再加两道锁：校准器只提名不裁决（eye 插座角色二分同构，eye-policy.toml L12-13）；落盘必走修订链人签（intent-chain-params L3「改任何值＝换指纹……走修订链」）。

**R6：泛化走私（新执行域绕内环）。**对策：Executor 接口立法含「新域驱动不得动内环」；阶段 5 机械验收内环零改动；新域能力只走「设备＋铭牌＋计划」数据件正门（NPL/ONT-15/ONT-17 先例）。

**R7：度量口径污染。**对策：故障率分母锁被接受数、单列人工放行子项、故障判定主体与证据来源先立法后跑数（阶段 4 前置）；三量纲不合流堵「合成好看的数」。

**R8：复现验收扯皮（服务端非确定性）。**对策：双轨——录音对表（同查询漂移即红，eye 先例）＋分布距离阈值走裁定；determinism 声明字段入账（3.6）。

**R9：底座存量红项与新设计的耦合。**设备孤儿覆盖门红着候裁（BACKLOG.md L7）、真模型联调未做（runtime/README.md L148）、C4 备跑中（PREREG-C4 冻结）。对策：锚点化的 AUD-02 孤儿面顺手收编孤儿问题；真模型联调排进阶段 1 交付；C4 照跑不动（两段冻结纪律），其读数喂阶段 4 度量校准。

---

## 六 待决策清单（按优先级；每项选项＋建议）

**D1 锚点代数落位**（优先级最高——阶段 0 开工前置）：A. 新立第 9 本册（如 anchor.toml）；B. 扩 layer-boundary.toml。**建议 A**：层边界册语义是静力学本体（其文件头 L1 自述），运行时锚点是另一域；ONT 已 24 条不宜再混；新册可让 Rust 双侧同批纪律（RUL rust-core-v1）单独对表。

**D2 类型系统路线**：A. T1 签名打底＋边挂谓词契约；B. 直接 T2 细化类型。**建议 A**（避免类型检查与判定内核耦合，复用现执法面；T2 思想保留在边级）。

**D3 统一 D 与 quarantine 的入法源方式**：A. 判定表数据件＋账本事件闭集扩员走裁定（照 RUL context-ledger 定事件形状先例）；B. 只做工具面不入册。**建议 A**——不入册即不可执法，quarantine 会退化成普通 reject。

**D4 SMT（P2 候选）是否引入**：**建议不引入**（外部依赖重、求解器版本钉死负担、与仓规零私设要对表新立纪律），永远留候选；若未来契约复杂度溢出 P1 表达力再议。

**D5 Executor 接口落点**：A. runtime/sihruntime/ 内新薄层（如 executor.py）；B. 仓根 py/ 新独立工具。**建议 A**：代码域全套在 runtime，薄适配就近、复用网关与账本零搬运；仓根工具留给提案收口（3.2）。

**D6 故障判定主体与证据来源**（阶段 4 前置立法，拍板 4 明确要求先定义）：A. 混合——机械（门红/测试失败/账本对不上）＋人裁（语义故障走裁定）；B. 纯机械；C. 纯人裁。**建议 A**：机械可统计进 F 分子，人裁件数单列（人裁本身是人工成本，正好进 c_h 口径）。

**D7 C5 实验排期**：外环校准器要吃实测数据。**建议**：C4 照冻结协议跑完，读数（判同质量/约束违反/成本三面）直接喂阶段 4 度量台账设计；C5 协议（Pareto 度量实验）在阶段 4 起草、两段冻结后再跑。

**D8 治理第四档「残余风险接受」的落账形式**：A. 升格独立事件型（residual_accepted）；B. 复用现有 escalate/neighbor_escalated 模式。**建议先 B 后视流量升 A**——事件闭集扩员有成本，先用现成模式跑起来，阶段 5 复盘再定。

---

## 七 一句话收束

**【建议】**底座的确定性内环直接当锚点链的判定内核用（门＋潮汐＋网关＋证据四件原班人马），要新造的只有五块——锚点册立法、边级契约、统一三值判定表、提案收口通道、外环校准器——且每块都有底座先例可抄（铭牌/待签草稿/事件扩员/PCM/修订链）。先拍 D1（锚点落位）即可开工阶段 0。
