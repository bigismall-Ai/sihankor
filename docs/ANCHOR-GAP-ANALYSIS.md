# 锚点差距分析——数学模型驱动 LLM 运行时框架 · 第 1 步盘点稿

> **盘点稿·待用户确认，非定稿。**
> 范围：只做现状盘点与差距分析（任务书第 1 项）；不做技术路线、不做形式定义、不做路线图。
> 盘点日：2026-10-24。盘点人：G 席子代理（ZCode/GLM-5.3）。
> 方法：先读再断——每条断言带文件指针（路径＋节名或行号）；读不透的标「未核实」。
> 全文三档标注：**【已确定】**＝有文件证据；**【建议】**＝盘点人判断；**【待决策】**＝需用户拍板。
> 术语首现带一句人话解释。

---

## 〇 一句话结论

底座的「确定性内环」已经是世界级扎实——20 道 fail-closed 门（关门就红、不跳过不默认）、哈希链账本、证据不可伪造、授权留痕全都在；**挡住目标框架的主缺口是三块：①LLM 当「提案生成器」的主干通道不存在（意图链是判同器不是提案器）；②锚点五元组的统一代数不存在（类型/判定/证据/参数散在五处）；③外环统计校准回路不存在（参数全是手写或未校准缺省，没有「人机比对信号→θ 更新」的飞轮）**。六个先行系统（AIKernel 等）在工作区文档里零命中，是最大的待补输入。

---

## 一 底座盘点（先说有什么，均有文件证据）

### 1.1 法源与执法两根结构 【已确定】

- 仓自述：sihankor＝「数学模型驱动范式的法源与执法面：判据住 core/law/ 与 core/mathematical-model/，执法工具住 py/，真机内核住 rust/，生成物住 generated/」；「一切门禁 fail-closed：缺件即红，不跳过不默认」（sihankor/AGENTS.md §这（约 L7）与 §两根结构（约 L11））。
- 八本公式册 135 条（sihankor/AGENTS.md §今日现数 L30；册文件见 core/mathematical-model/*.toml）：layer-boundary ONT 24、tide-transaction GRA/TID/THM/AUD 37、nameplate-registry NPL 14、roundtrip-closure RT 12、intent INT 17、evidence EVI 4、context CTX 16、agent-runtime AGT 13。
- 九条公理带 Lean 证书（core/law/axioms/：AX-ALPHA/APPEND/CANON-SUBSET/HASH/LEX/PAIRING/REP/GLOSS/ORPHAN-DEMO，各带 .lean/.toml/-CHECK.md）。
- 45 件签发裁定（core/law/rulings/ 目录实数 45 件，ls 核对）；词册 34 词条（core/law/terms.toml，grep 计数）；铭牌 15 张（core/law/device-plates.toml，grep [[plate]] 计数：transcriber、open_file、read_bytes、normalize_text、search_keyword、clock_pair、diff_time、threshold_gate、independent_verifier、context_assembler、eye-ngram、eye-llm-judge、eye-scripted-judge、eye-c7tower、intent-chain）。
- 执法面：20 道门（py/gates.py GATES 表 L57-78，实数 20 条含意图链门）；「门与 CLI 注册表双向对齐＋内存负例三型自证」（py/gates.py L81-133）。

### 1.2 关键概念在底座里的现住所（逐件对表）

| 目标框架概念 | 底座对应物 | 指针 |
|---|---|---|
| 类型（决定可连接性） | 基础件带口 sig(i)=(In(i),Out(i))；口对不上不接；换格式必须过桥 | ONT-01/04/05（core/mathematical-model/layer-boundary.toml L15-48） |
| 组件与验收 | 组件三件齐（计划/参数/验收）；验收不过不通过 | ONT-10/17、ONT-23（layer-boundary.toml L80-90、L117-122、L163-168） |
| 图与路径 | 三族一张图 DAG；波及面=正向闭包；编排出环当场拒绝 | GRA-01/04、TID-01（tide-transaction.toml L16-49、L82-88） |
| 路径级判定内核 | 闭合三条件（配对∧哈希对∧重算全过）；全成或全退（commit/rollback）；逐边回执 | TID-05/06/10/11/12（tide-transaction.toml L111-171） |
| 证据 | 三值判 pass/fail/unknown；生产者不得自证；状态只存引用；验收吃证据 | EVI-01..04（core/mathematical-model/evidence.toml L13-41） |
| 拒绝一等状态 | reject(x)⟺rollback(x)；tool.rejected 落账；fail-closed 门 | GRA-12（tide-transaction.toml L75-80）；engine/runtime/sihruntime/tools.py L164-171 |
| 授权留痕 | 副作用须人签（绑定动作哈希）；提交绑树哈希；审批记名 | AGT-10/11（agent-runtime.toml L62-74）；gateway.py L99-152 |
| 控制平面独占执行 | 拼装只许总台（网关）；工具必在铭牌；push 不登记 | ONT-03、AGT-02/12（layer-boundary.toml L29-33；agent-runtime.toml L19-30、L75-80）；engine/runtime/sihruntime/tools.py L1-15「唯一的副作用点」 |
| 上下文与复现 | 上下文钉版（规范形指纹）；账本只记引用；丢弃留痕 | CTX-03/04（context.toml L23-34）；AGT-13（agent-runtime.toml L82-87） |
| 可校准参数 θ | 参数三档来源纪律（tower-scored/hand-authored/uniform-v0），改值=换指纹走修订链 | core/law/intent-chain-params.toml 全文（L1-56） |
| 意图识别 | 十原语三导出 v5；Φ 四函数逐式实现（INT-09..12），精确有理算术，夹具即单测 | research/INTENT-MODEL.md 全文；py/intent_chain.py L4-15、L66-97、L373-425 |
| 判同塔（概率性组件） | c7 ONNX 判同器（eye-c7tower），链对塔强依赖、缺席即红不降级 | py/intent_chain.py L103-156（Tower 类）；core/law/eye-policy.toml [c7] L38-43 |
| 外环的雏形件 | 政策修订链＋冻结考题组＋录音对表＋新鲜度门；预注册实验纪律 | core/law/signoff-policy.toml L1-8；eye-policy.toml L16-17；experiments/exp-runtime-ab/PREREG-C4.md §〇 |
| 真机内核 | Rust 四核（lex/parse/alpha/identity）与 Python 逐字节对表，权威不翻 | rust/sihankor-core/src/（目录实核）；ROADMAP.md D10（L55） |
| 铁鸟对照 | PCM 每批量测「法源预测 vs 铁鸟实测」偏差，零未处置偏差才绿 | py/ironbird/pcm.py；ROADMAP.md D6（L52） |

### 1.3 运行时现状 【已确定】

- runtime/sihruntime/（约 2248 行）：engine（事件溯源调度、账本唯一事实源）/gateway（唯一副作用点，执法 AGT-01/02/03/06/10、EVI-02、ONT-24）/ledger（哈希链）/devices（铭牌）/providers（剧本演员＋OpenAI 兼容适配器）/context（ctx@1 适配器）/policy（工牌与计划）。目录实核与 runtime/README.md §目录（L95-120）。
- 三种治理臂 A/B/C/D 对照（runtime/README.md §三种治理臂 L82-92）：B=自证放行、C=独立验收、D=全治理须人签；裸臂 A 由 experiments/exp-runtime-ab/run_arm.py 直跑。
- 限度（runtime/README.md §限度 L153-160 如实声明）：单机单会话串行；默认剧本演员（确定性脚本，不演示智能）；「真模型联调尚未做」（README §接真模型 L148-149）；审批是记名不是密码学签名。

### 1.4 实验线现状 【已确定】

- A/B/C/D 治理对照实验线：C3（上下文管理）已终报、C4（意图链×上下文）备跑——协议与钉两段冻结、8 题×3 次×2 臂×3 档=144 格、判卷零 LLM、$20/900 秒硬顶（experiments/exp-runtime-ab/PREREG-C4.md §〇-§七）。runner 契约冻结：输出含 card/decision/tokens/overflow（C4-RUNNER-CONTRACT.md §二）。
- 判同塔模型线：718 金标终卷定版，学生（c7）AUC 0.8405、M 席 0.9205（experiments/ort-unify/RESULTS-GOLD-FINAL.md §六）；任务书称「E2E 全链大考全绿」未在本盘点中逐文件复跑核实——标【未核实，任务书陈述】。
- 注：exp-runtime-ab 与 ort-unify 实际位置在工作区根 experiments/ 下（/Users/moc/workspaces/SiAgent/experiments/），不在 sihankor 仓内（ls 核对：sihankor/ 无 experiments 目录）。

---

## 二 逐概念对照：目标 → 底座，三档判定

### 2.1 锚点代数 A_i=(τ_i, S_i, φ_i, ε_i, θ_i)

「锚点」人话：链条上的每个节点都是带类型的数学对象，五个字段分别管「能跟谁连、说什么事、怎么判、拿什么证、哪些数可调」。

| 元 | 底座现状 | 判定 |
|---|---|---|
| τ 类型（可连接性） | 设备层有口型制（ONT-01/04：In/Out 口、口对不上不接、桥即基础件），是类型化连接的局部实现；但「一切候选节点（公式/设备/意图/提案）统一带 τ」的类型系统不存在——公式靠 fact_id 全局唯一（tide-transaction.toml L13 注「整目录加载撞 id 即拒」），意图链的意图只是二值枚举 {same,different}（py/intent_chain.py L267） | **部分具备**：设备层口型有；统一锚点类型无 |
| S 语义域与公理 | 公理册 9 条全局共享（core/law/axioms/），每条公式带 axiom_context 指针（各册 schema 行）；语义域按册分 8 本。锚点级「每锚点自带局部公理集」只有 axiom_context 一层弱对应 | **部分具备**：全局公理层有；锚点局部语义域无 |
| φ 判定/观测算子 | 20 道门全确定性 fail-closed（py/gates.py 文档串 L9-39）；witness 有限赋值求值、缺项即红（py/witness.py L13-18）；潮汐判定内核 TID-05/06/11/12 逐边检查。但门是仓级的，不是「每锚点一个 φ」 | **部分具备**：确定性判定内核有；逐锚点 φ 无 |
| ε 证据类型 | EVI-01..04（三值、不自证、只存引用、验收吃证据）＋independent_verifier 设备（py/ironbird/evidence.py；铭牌在册）。「证明/模型检查报告/测试轨迹/统计证书」的四类证据类型学不存在——底座证据=三值判定+引用集，不分型 | **部分具备**：证据结构有；证据类型学无 |
| θ 可校准参数 | intent-chain-params.toml 三档来源纪律＋改值换指纹走修订链（L1-4），是 θ 治理的直接对应物，但只此一处成制度；eye-policy 的 hot_k/floor=0.50 是「实测校准值」（eye-policy.toml L35-43）但 BACKLOG 明记「候真会话语料回来走修订链再校」（BACKLOG.md L64）；无全局「θ 是飞轮唯一可改物」立法 | **部分具备**：单点制度有；全局框架无 |

【建议】底座的「基础件/铭牌/公式」三套对象可以视为锚点代数的三种特例，但缺一个把三者统一为五元组的上位抽象——这是第 2 步设计的核心工作，不是底座已有的东西。

### 2.2 链条＝锚点图上的路径，边携带前置/后置契约

- 图与路径：【已确定】G=G_imp∪G_orch∪G_prov 三族一张图（GRA-01，tide-transaction.toml L16-21）；Affect(x)=closure(G,x) 波及面沿图现算（TID-01）；无环强制（GRA-04/06/07/08）。
- 逐边检查：【已确定】潮汐的涨/落两趟沿闭包逐边留回执、判闭合（TID-03/04/10/11/12），形式上就是「判定内核沿路径逐边检查，任一边拒绝则整体不进执行」（TID-06 全成或全退）。
- 边携带契约：**缺**。底座的边只有类型级检查——ONT-04 口对接（Out(dj)=In(dk) 或有桥），没有谓词级的前置/后置条件挂在边上。组件有验收门（ONT-17）但那是节点级不是边级。
- **判定：部分具备（图/路径/逐边判定内核有；边级谓词契约缺）**。

### 2.3 判定 D∈{accept, reject, quarantine}

「三值判定」人话：机器看完证据只能给三种回答——收下、退回、先关隔离区看看（既不算过也不算死）。

- 底座散落着三套三值：【已确定】证据三值 pass/fail/unknown（EVI-01）；处置三值 auto/packet/ruling（signoff-policy.toml L14 dispositions 闭集）；近邻处置三值 distinct/withdraw/escalate（BACKLOG.md L26）；潮汐二值 commit/rollback＋判退（GRA-12）。
- 「unknown/escalate/packet」功能上接近 quarantine（转人审），但语义是「退人裁决」不是「隔离观察后可自动复核」。底座无隔离区对象（被隔离候选的暂存/复核/过期面不存在）。
- **判定：部分具备（三值材料齐、无统一 D 原语、无隔离区语义）**。

### 2.4 双环（内环确定性、外环统计校准）

- 内环：【已确定】已具备且极强——门/网关/潮汐全确定性、fail-closed、双跑逐字节一致（ROADMAP D7/D10「双跑确定性」验收行）、精确有理算术无浮点（py/intent_chain.py L15-16、intent-chain-params.toml [arithmetic]）。
- 外环只能改 θ 不能改 φ：【已确定】制度面已具备——「判据住法源侧数据件，代码只求值」「执法不自立判据」（sihankor/AGENTS.md §两根结构 L11）；「改判据走法源（随裁定、随签核）」（同 L11）；参数件改值=换指纹（intent-chain-params.toml L3）。这正是「外环不能改判定语义」的现行表述。
- 外环的统计校准回路：**缺**。【已确定】现状全部参数档标注 hand-authored 或 uniform-v0（intent-chain-params.toml [kernel_t] L28「未校准缺省平稳表：训练版是 v1 另批的事」）；唯一 tower-scored 件靠判同塔（训练在 ort-unify 实验线完成，experiments/ort-unify/RESULTS-GOLD-FINAL.md）。塔训练→入链（intent-dock-1 裁定）是一次真实的外环迭代样本，但它是人工搬运（裁定+换指纹），不是「人机比对信号→有界更新→版本化策略→自动反馈」的机制。漂移检测有雏形（录音对表「同查询响应漂移即红」eye-policy/BACKLOG L29；冻结考题组每批全跑 eye-policy.toml L16-17）。
- **判定：内环已具备；外环部分具备（版本化/漂移检测/对抗审计雏形有；自动校准回路、有界更新、证据过期无）**。

### 2.5 硬约束逐条

| 硬约束 | 底座 | 判定 |
|---|---|---|
| 判定语义不可学习 | 法源/执法两根、零走私（AGENTS.md §两根 L11）；「公式是唯一说了算的东西；代码只是执法」（AGENTS.md L7） | **已具备**（制度面） |
| 证据不可伪造 | EVI-02 生产者不得自证（gateway.py L251-255 执法）＋哈希链账本（ledger.py）＋账本可重放（TID-07）＋审计回放（红线六审计，BACKLOG L26） | **已具备**（账本层；「证据先验」作为可学习对象不存在，无需防） |
| 拒绝是一等状态 | GRA-12 判退即回滚；tool.rejected 留痕（gateway.py L164-171）；fail-closed 缺件即红 | **已具备** |
| 授权留痕 | AGT-10 副作用人签、审批绑动作哈希（gateway.py L99-152）、提交绑树哈希（AGT-11）、台账 append-only | **已具备**（限度：记名非密码学签名，runtime/README.md L157 如实声明） |
| 内环 fail-closed | 20 道门全 fail-closed（AGENTS.md L7「缺件即红，不跳过不默认」）；装配器失败关闭（ROADMAP D16） | **已具备** |
| 推理层不得直触执行平面 | 网关独占组合点（ONT-03 总台独拼；gateway.py「唯一的副作用点」L1）；工具必在铭牌（AGT-02）；push 根本不登记（AGT-12） | **已具备** |
| 可复现边界 | 【已确定】有：ctx_version 规范形指纹（CTX-04）、账本只记引用可重放、录音面带响应哈希（eye-recordings）、双跑确定性门。**缺**：模型版本与采样参数（temperature/seed/top_p）未进运行时账本——model.requested 只带 ctx_hash/input_tokens（gateway.py L216-225）；实验侧有 record.model 逐字核（PREREG-C4.md §〇 冻结面）但运行时侧无。「服务端非确定性」无声明面 | **部分具备** |
| 优化目标＝最小化（接受后故障率＋λ1·验证成本＋λ2·人类纠正成本） | **缺**。底座有测量件（PCM 偏差报告、A/B/C/D 臂对照实验量「独立验收的增益与代价」——runtime/README.md §三种治理臂 L82-92 的设计目的就是量这个），但没有任何地方写下这个目标函数，接受率/成本未进统一优化口径 | **缺**（经验基础在） |
| 飞轮须版本化/有界更新/漂移检测/对抗审计/证据过期 | 版本化=指纹+修订链（已具备）；漂移检测=录音对表+冻结考题+新鲜度门+双跑确定性（雏形已具备）；对抗审计=负例自证+变异对照+注入防线+红队绊线（已具备，BACKLOG L32 部分候办）；**有界更新=无**（无更新幅度/频率约束）；**证据过期=部分**（RT-05 新鲜、CTX-12 陈旧传播、GRA-13 陈旧即版本不等——都是「上游变则陈旧」，无 TTL 式证据自身过期） | **部分具备** |
| 人机治理接口四档（机器已验证／仅统计证据／依赖未证明假设／残余风险接受） | 【已确定】「机器已验证」=pass＋证据引用（EVI-04）；「残余风险接受」≈escalate 人裁后放行（neighbor_escalated＋人工终裁，BACKLOG L26）；「依赖未证明假设」有一个真实例——AX-HASH 分诊「抗碰撞是密码学假设，不是定理；证明锚永远给不出」（BACKLOG.md §公理升格 L89），但这是冷档记录不是治理接口档位；「仅统计证据」档完全无对应（底座无统计置信度分级面） | **部分具备**（一档半有、两档弱或无） |

### 2.6 LLM 的位置（目标框架的第一句：LLM 只作不可信的概率性提案生成器）

- 【已确定】底座现在 LLM 出现在三处：(a) runtime 写手/验收员（providers.py 有 OpenAI 兼容适配器，「真模型联调尚未做」runtime/README.md L148-149）；(b) eye-llm-judge 提名者（锚定录音可回放，缺席不瘫，eye-policy.toml [llm]）；(c) 实验线判读（M 席/GLM/deepseek 多席位判同，RESULTS-GOLD-FINAL.md）。
- 【已确定】三处 LLM 都被当「不可信输入源」对待：eye 的 LLM 只能提名不能定排（定排者必须确定性——eye-policy.toml L12「必须 deterministic——加载即拒非确定者」）；runtime 写手的产出必须过独立验收＋人签才落历史（runtime/README.md §它到底做了什么 L46-67）。
- **缺的主干**：「LLM 产候选→候选进锚点链→逐锚点判定→进执行」的提案通道不存在。意图链（intent_chain.py）吃的是人喂的 task.json＋历史件、吐 same/different 判同卡——它是判定器不是提案生成通道；intake 通道吃的是人写的公式草稿（py/intake.py）。底座「工具出题、人（或代理）填表、工具机械收表」（AGENTS.md L7）的填表侧目前是人/代理手工，没有 LLM 概率提案→机械收表的接口。**判定：缺（方向一致、通道无）**。

---

## 三 四个清单

### 3.1 差距清单（按「挡不挡得住最小可行链」排序）

「最小可行链」人话：一条 LLM 出主意→机器查契约查证据→三值判定→执行→记观测→反馈调参的完整链子。

| # | 差距 | 挡不挡 | 现状与指针 | 档 |
|---|---|---|---|---|
| 1 | **LLM 提案生成通道不存在**：意图链是判同器（same/different），intake 吃人写草稿；没有「LLM 概率性产锚点候选→机械收表」的接口 | **挡**（链的入口） | §2.6；py/intent_chain.py L231-367（吃 task.json）；py/intake.py | 已确定 |
| 2 | **锚点五元组统一代数不存在**：τ/S/φ/ε/θ 五元散落在口型/公理册/门/证据册/参数件五处，无统一锚点对象与「链=锚点图路径」的上位抽象 | **挡**（链的骨架） | §2.1；对照 §1.2 表 | 已确定（现状）＋建议（需新立） |
| 3 | **边级前置/后置契约缺**：ONT-04 只查口型相等，边不携带谓词级前置/后置条件 | **挡**（逐边检查的语义深度） | §2.2；layer-boundary.toml L36-39 | 已确定 |
| 4 | **外环统计校准回路缺**：无「人机比对信号→θ 有界更新→版本化策略→反馈内环」机制；参数全手写/未校准缺省 | **挡**（外环本体） | §2.4；intent-chain-params.toml [kernel_t] L28 | 已确定 |
| 5 | **统一判定原语 D 与隔离区缺**：三套三值各自为政；quarantine（隔离观察、可自动复核、会过期）无对应物，现有 unknown/escalate 是「退人」不是「隔离」 | **挡一半**（判定语义可先收敛现有三值，隔离区可后补） | §2.3 | 已确定 |
| 6 | **优化目标函数缺**：无「最小化接受后故障率＋λ1 验证成本＋λ2 人类纠正成本」的显式目标与度量口径；测量件（PCM、A/B/D 臂）已在 | 不挡最小链（可先跑后立目标），挡「飞轮往哪优化」 | §2.5 优化目标行 | 已确定 |
| 7 | **复现边界不全**：模型版本、采样参数（temperature/seed）、服务端非确定性未进运行时账本；实验侧有 model 逐字核、运行时侧无 | 不挡最小链（账本骨架已在，补字段即可），挡「输出分布可复现」验收 | §2.5 复现边界行；gateway.py L216-225 | 已确定 |
| 8 | **治理接口四档缺两档**：「仅统计证据」「依赖未证明假设」无档位对应（后者仅 AX-HASH 一条冷档实例） | 不挡最小链，挡人机共治的成熟形态 | §2.5 末行 | 已确定 |
| 9 | 证据过期（TTL/时效）无、飞轮有界更新约束无 | 不挡最小链 | §2.5 飞轮行 | 已确定 |
| 10 | 已知候办窟窿（底座自身欠账，非对照目标新发现）：设备孤儿待裁红着（BACKLOG.md L7）、真模型联调未做（runtime/README.md L148）、子代理委派/shared 未执法（BACKLOG L73）、C4 未跑（PREREG-C4 冻结备跑） | 视后续设计而定 | BACKLOG.md 各行 | 已确定 |

底座不必补的（目标框架有、底座已有且扎实，列出防重复建设）：确定性 fail-closed 内环、账本/审计/回放、证据不可伪造与独立验收、授权留痕、控制平面独占、公理+Lean 证书+变异对照+负例自证、意图识别数学模型 v5 及其精确有理实现、预注册实验纪律、Rust/Python 双核对表。

### 3.2 关键假设（盘点时不得不做的）

1. 【假设】「执行/执行平面」按底座现状理解为「设备调用+组件跑批+git 提交」这一域（runtime 与铁鸟的执行面都是改代码/跑测试/提交）。目标框架若要把执行面扩到任意动作域（交易、运维、机器人），差距面会变大——待用户定。
2. 【假设】六个先行系统名是任务书内部代号；盘点只搜了工作区文件系统（未做外网检索），搜不到即按任务书口径列「待补输入」，未编造其内容。
3. 【假设】意图链的 same/different 判同被视为目标框架「意图识别」的实现侧入口之一，而「提案生成」另有通道——这个分工是我的对照判断，任务书未明说。
4. 【假设】「锚点」与底座「基础件/铭牌/公式 fact」的映射（§2.1 表）是盘点对照用的建议映射，不是底座已有的等式。
5. 【假设】exp-runtime-ab 与 ort-unify 按实际位置（工作区根 experiments/ 下）盘点；任务书把它们写在 sihankor 语境里，按「同一工作区的实验线」采信。
6. 【假设】任务书所述「C4 备跑中」「E2E 全链大考全绿」等在制状态按文件证据采信（PREREG-C4.md 冻结件在），未复跑实验核实。

### 3.3 待补输入（需用户给的）

1. **六个先行系统材料**：AIKernel、TPMN-PSL、VeriWeave Govern、Lumina、CSL-Core、CHASE 的文档/论文/链接或其内部设计稿。没有它们，第 2 步的「先行经验对照」一节只能空转。
2. **执行平面范围裁定**：目标框架的「执行」是否就限定在底座现有域（改代码/跑测试/提交），还是要泛化为任意动作域。
3. **优化目标三系数口径**：接受后故障率怎么度量（PCM 偏差？测试失败率？）、λ1/λ2 验证成本与人类纠正成本的计量单位（token？人时？裁定件数？）。
4. **「契约约束下输出分布可复现」的判定法**：服务端非确定性下，分布复现的验收判据用什么统计口径（N 次重跑的分布距离？录音对表？）。

### 3.4 先行系统材料搜寻结果

- 搜法：全工作区文件名与内容检索 `AIKernel|TPMN|VeriWeave|CSL-Core`（全部 .md/.toml/.txt 零命中）与 `\blumina\b|\bchase\b`（research/、agent-framework/、sihankor/ 文档零命中）；不限扩展名的全量 grep 仅在 experiments/ 下的 tokenizer.json（模型词表）与 exp-012/015 运行残留 JSON 中出现普通英文词碰撞（如词表里的 lumina/chase），判定为噪音。
- 结论：**六个先行系统在工作区内无任何真实材料，全部列为待补输入；本盘点未引用、未编造它们的任何内容。**【已确定】

---

## 四 结语（一句话）

底座已经把「内环」的一整套——确定性判定、账本、证据、授权、控制平面——修成了制度化流水线，且有数学法源、Lean 证书和双核对照；目标框架要在这上面补的是「锚点代数统一抽象、LLM 提案通道、边级契约、外环校准飞轮」四件大事加三件小件（统一 D 原语、复现边界字段、治理四档）。第 2 步技术路线设计前，请先给 3.3 的四项输入、并对 3.2 的假设逐条点头或纠正。
