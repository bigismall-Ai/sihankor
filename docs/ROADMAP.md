# ROADMAP · 数学模型驱动范式落地（v1）

> 规划冷档：本件是编排对表的依据，不是法源；改版须留痕（文末修订行）。
> 总纲：公式是唯一说了算的东西；代码只是执法；人话只是解释；一切实测对不上的法，按制度回炉。
> 骨架：抄飞机厂／晶圆厂已验证的五制度——单一权威物、分层冻结接口、风险分级验证、闭环校准、证据包取证。
> 授权：用户 2026-10-22 会话明令主编排按现有项目方向自行决策（决策记录见文末）。

## 阶段一：账本世界打磨

| 批 | 内容 | 验收（可证伪） |
|---|---|---|
| A | 核签包补全五件套（变更清单／波及闭包／查重比对／人话 lint／RT 四检），intake 落盘自动产出，判据住政策件 | 每笔入库自带全套证据；篡改包内任一项即红 |
| B | 视图模板升格为法源侧数据件（章节与槽位全数据化，裁定立制）＋总览 HTML 印回指列与材料册清单 | 模板改动走裁定不走改码；人看的每张脸可追溯 |
| C | 誊写法先行（处置状态机入册成公式：pending 非人签不得转 derived、转移留痕可重放；SCHEMA 升格搬家）＋誊写员 v1（纯机械，人点头落册，不接 LLM） | 口述→草稿→人签转正跑通；第一台真设备走铭牌登记门 |

## 阶段二：判卷机送去鉴定

- canonical 归一、身份派生、fold 折叠三算法在 Lean 里对着 AX-HASH／AX-ALPHA／AX-APPEND 条文外部证明；补五张证书体检（AX-REP、THM-01、THM-02、AX-ALPHA、AX-CANON-SUBSET）。
- 纪律：证明只进 CI 不进运行时。
- 验收：三算法证明证书过 CI；证不出＝抓到真 bug，修到证出或如实挂账。

## 阶段三：铁鸟（校准制度起点）

1. 先立法：组件层入册（ONT-10 启用、运行时公理族、证据族自预研件 §2.6 搬家）（2026-10-24 完成，见 D5）；
2. 铁鸟环境：设备按铭牌注册、组件按法源装配、网关照总台法执行、事件照潮汐入账——地面联试不接真活（2026-10-24 完成，见 D6）；
3. PCM 常驻监测：每批跑标准任务集，量测偏差（2026-10-24 完成，进 gates 第十四道门，见 D6）。
- 验收（学工程批）：**法源预测的事件流 vs 铁鸟实测的事件流的偏差对照报告**——偏差量化逐条归因，不合格者回炉走誊写→公式→潮汐改法通道。首轮回炉必须走完整通道。（2026-10-24 完成：报告 generated/ironbird/report.md 首跑 4 任务 15 台次零偏差如实写零；首轮回炉（实现漂移型）五步全留痕复验归零；零漂移批次走「修设备」正门，法源错型才走改法通道——RUL iron-bird-env）

## 阶段四：真机（Rust 核心）

- 铁鸟验收单即真机规格书；Rust 核心过铁鸟同一套验收单；铁鸟保留为地面对照台。（2026-10-24 完成，见 D7：rust/sihankor-core 四模块——ledger 哈希链逐字节复刻／devices 七件照铭牌／gateway 唯一组合点执法／pcm 跑批；同一夹具、同一装配册，Rust 账本与铁鸟 Python 账本逐事件哈希一致且整本逐字节一致——4 任务 52 事件偏差 0；对表执法面 py/ironbird/crosscheck.py 进 gates 第十五道「真机对表」门；RUL rust-core-v0）
- 判卷机核心移植（身份计算面）——分词／解析／α-归一渲染／canon_free 第二规范形／ctx_version／content_parts／derive_identity／公理版本；权威不翻（身份计算权威仍是 Python，Rust 只证逐字节一致），语法扩展双侧同批纪律预立。（2026-10-24 完成，见 D10：lex／parse／alpha／identity 四核心模块＋boundary 进界面＋bin kernel-parity；95 条身份逐行逐字节一致 diff 零差、ctx_version 对九公理全部 512 组子集正逆双喂、cargo test 51 例全绿；第十七道「内核对表」门 py/kernel_check.py；RUL rust-core-v1）
- 意图层随真机需求扩语法（准入：有真货需要才扩）。（候 v1：未动工——双侧同批纪律已预立于 RUL rust-core-v1 §四）
- 验收：Rust 核心产出与铁鸟逐项对表一致（身份、账本链、事件流）。（事件流与账本链 2026-10-24 完成——逐事件哈希一致＋整本字节一致；身份 2026-10-24 完成——D10 内核对表 95/95 逐行逐字节一致，权威不翻）

## 阶段五（候）：上下文管理

- 立法已入册（CTX-01～14，RUL context-entry）：装配、预算、丢弃留痕、规范形版本、入选有据、摘要保引用、交接不扩权、工具输出独立复核、花费可复算、意图服务、陈旧传播、显式共享、预算双面。
- 下一步＝上下文装配器设备（NPL-01 铭牌／预算住章程／丢弃留痕／ctx_version／摘要／交接）→ C3 对照（C vs C3）→ 再谈 Rust 编排移植。**代码未写。**

## 贯穿红线

判据住法源侧；执法／立法分界；零静默漂移；每法有消费者、每检查有反例；人签政策与立法、机器签实例、证明只进 CI；散文不承重但留痕。

## 决策记录（主编排自决，随批追加）

- D1（开工前）：ROADMAP 落仓库根（与 BACKLOG 同级），定位规划冷档非法源。
- D2（阶段一批 A，2026-10-24）：签核包五件套字段闭集住政策件 [packet] 段（RUL signoff-packet）；intake --write 落盘自动产包；红线三扩面包文件四查。
- D3（阶段一批 B，2026-10-24）：视图模板升格法源侧数据件 core/law/view-template.toml（RUL view-template）；槽位闭集四种、加载即验失败关闭；总览印回指列与材料册互链。
- D4（阶段一批 C，2026-10-24）：誊写法先行（RT-11／RT-12 经通道入册）；SCHEMA 升格搬家 core/law/material-schema.md；誊写员 v1 纯机械落地、第一台设备走铭牌登记门（RUL transcriber-v1，铭牌 core/law/device-plates.toml）。
- D5（阶段三第 1 条，2026-10-24）：铁鸟先立法——组件层缺口两条经通道入册（ONT-22 执行必入账：每台设备调用一条、进出口哈希齐；ONT-23 验收不过不通过）；证据族自预研件 §2.6 搬家建书（core/mathematical-model/evidence.toml，EVI-01～03，参考件非法源、改写成解析器子集口径）；铁鸟最小设备族七件按 NPL-01 预登铭牌（组件不入铭牌自此成例）；RUL iron-bird-laws。
- D6（阶段三第 2/3 条，2026-10-24）：铁鸟环境＋PCM＋首份偏差对照报告＋首轮回炉——七件设备按铭牌实现带自证（py/ironbird/devices.py）、两件组件按 ONT-10 三件齐装配（py/ironbird/plans.toml）、网关唯一组合点执法（ONT-03/04/15/16/17/22/23＋TID-03/04，py/ironbird/gateway.py）、PCM 双侧对照（预测侧＝法源＋夹具机械推出不跑设备；实测侧＝铁鸟真跑；py/ironbird/pcm.py）、铁鸟账 generated/ironbird/ledger.ndjson（哈希链复用 tide_poc 机制）；首跑 4 任务 15 台次零偏差；首轮回炉（实现漂移型：search_keyword 漂移件）注入→抓到（1 哈希偏差＋自证红）→归因→修设备→复验归零，五步入回炉账 rework-log.ndjson；gates 扩第十四道「铁鸟」门（PCM 全跑＋报告新鲜度＋零未处置偏差）；存量公式零指纹漂移；RUL iron-bird-env。
- D7（阶段四，2026-10-24）：真机 Rust v0＝运行时内核（设备＋网关＋账本哈希链＋PCM 执行，rust/sihankor-core），身份派生与公式解析暂留 Python 法源侧（候 v1）；真机验收＝过铁鸟同一套 PCM 验收单——对同一夹具、同一装配册，Rust 事件流与铁鸟 Python 账本逐事件哈希一致（本批达成整本逐字节一致）；对表执法面 py/ironbird/crosscheck.py 进 gates 第十五道「真机对表」门（构建＋跑批＋逐事件对表零偏差＋双跑确定性＋报告新鲜度；负例双证：盘上篡改红、Rust 漂移注入红）；RUL rust-core-v0。
- D8（首飞前地勤，2026-10-24）：三颗已知松螺丝收口（RUL preflight-screws）——①不确定度传播律：ONT-24（纯设备不缩小不确定度，只立下界不立传播公式）经通道入册；值带 unc 槽随流传播、网关 dev.record 前断言违者拒记，Python 与 Rust 双侧同步、第十五道门对表逐字节一致（56 事件偏差 0）；②证据族执法面：EVI-04（验收吃证据）入册＋新设备 independent_verifier（独立复算自夹具期望面，不调被验组件）产三值判定、账面只存引用（事件闭集五型→六型＋evidence）、gate 吃证据（无证据或非 pass 不得过）、PCM 报告加证据节、负例双证（自证拒／指空红）；③D1 收签流：signoff.py sign/reject 子命令落 human_signed/signoff_rejected 事件（政策 event_kinds 扩两员），红线三→五（老包无签红、签事件指空红），存量七包补签＋新两包同批签讫（九包全签）；词册补不确定度、符号表补 unc；存量公式零指纹漂移（92→94 只新增）。
- D10（阶段四 v1，2026-10-24）：判卷机核心移植（RUL rust-core-v1）——lex／parse（与 Python 完全同一优先级与结合性）／alpha（render/canonical/canon_free，占位名口径照 AX-ALPHA.lean）／identity（content_parts/derive_identity/ctx_version/公理版本，编码链口径照 AX-HASH.lean）＋boundary 进界面（law_in/json_in，零新外部 crate、不加 serde）＋bin kernel-parity（全册重算出 rust-identities.tsv 带源哈希）；**权威不翻**（身份计算权威仍是 Python，Rust 只证逐字节一致；Rust 算出不一致先假定 Rust 错；翻权候另一裁定）；验收＝第十七道「内核对表」门（py/kernel_check.py：构建＋重算 95 条身份与 identities.tsv 逐行逐字节零差＋双跑确定性＋向量面 cargo test 全绿＋新鲜度）；向量件 generated/model/kernel-vectors.json 由 py/kernel_vectors.py 实跑产出（95 公式双规范形＋content_parts 原串＋9 公理版本＋512 组 ctx_version 正逆双喂＋退人档 3 例）；负例双证（Rust 占位名漂移注入门红三路、向量篡改不新鲜红）；语法扩展双侧同批纪律预立（单侧扩即红）；零分歧（Python 实现与 Lean 证书规格无不符）。
- D11（CLI 批，2026-10-24）：CLI 注册表立制（RUL cli-registry，两笔落地）——core/law/cli-registry.toml 承重配方数据件（仓内全部 CLI 一行一件＋runtime 指针行 scope="runtime" 未收编）＋共享加载器 py/cli_registry.py＋统一入口 sih 薄壳（py/sih.py：名→注册表转发，壳里零私设规则）＋GATES 单一事实源（gates 表改「门名·注册表命令名·固定参数」，路径运行时解析；门与册双向对齐查＋内存负例三型自证；coverage 值守面真身正则机械适配）；第二笔 guide 自报（py/guide.py 三层：事实／模板 core/law/agents-template.toml／渲染，双模 --json，全部机械抽取现数）＋第十八道「自报」门（册盘对表、usage 机械抄、AGENTS 新鲜度，负例四型自证）＋仓根 AGENTS.md 生成物化（首渲进 git，头标勿手改，手改即红）；门数十七→十八。

## 首飞记录（2026-10-22）

- 用户原话「从今往后，这个仓不许有没有签核包的提交。」经全链入册为 GRA-14；执法面＝提交钩子＋第十六道提交门；飞行日志见 core/law/rulings/first-flight.md。
- 决策 D9：首飞两次人签由 ZCode 代录（记名 moc，依据用户原话）；回声断言与口述断言双锚不合并，候清册裁。
- D12：guide 抽取面＝git 跟踪事实（未跟踪不入脸）——合并后主检出含未跟踪 runtime/ 使自报门红，病根是脸读盘况；脸只反映已提交的仓，否则新鲜度门成盘况门。
- D13（上下文管理立法，2026-10-26）：CTX-01～14 经 intake 入册（context.toml 新建；词册补上下文/小节/交接/摘要；符号表补本批 30 行 proposed）；一名一义裁决——`ctx` 2 元、`handoff` 3 元、`shared`/`budget` 函数、`declared` 一元，不新增 `has_shared`/`shared_set`/`has_budget`/`declared_budget`；CTX-06 derived_from RT-03、CTX-08 RT-02、CTX-11 焊 intent、CTX-12 接 GRA-13/RT-05、CTX-09 接 EVI-02；Lean 保留字 `match`/`section` 只在骨架译名 `u_match`/`u_section`（法源名不动）；见证 232/232、Lean 7/7、内核 109/109、视图加 context 书节；14 个 D1 包由签发人按用户明令代录签讫；RUL context-entry。**上下文代码未写**，C3 对照候后续批。
- D14（probe 批，2026-10-24）：五层近邻漏斗＋签核近邻处置立制（RUL probe-layers，两笔落地）——第一笔 py/probe.py 新工具（L1 canon 同／L2 canon_free 同复用 tide_poc、L3 骨架指纹 shape_of 全标识符按类占位 P/F/C、L4 词条与符号族反查、L5 字符 2/3/4-gram 余弦纯 Python 离线确定；sim_fn 可插拔＋铭牌＝规格串哈希，v2 换分意器＝换装换铭牌审计自动对表；注册 cli-registry in_gates=false 只列不判不进门）；第二笔签核六件套与处置事务——build_packet 增 neighbors 节（L4/L5 合并 topk=8 住政策件）、政策件 [neighbors] 段（sim_threshold=0.80、处置三值 distinct/withdraw/escalate、理由地板词表）、sign 扩 --neighbor 处置事务（热集缺处置拒签；withdraw 落 signoff_blocked_neighbor、escalate 落 neighbor_escalated 包转待人裁红线四豁免、distinct 全文进 human_signed）、注入防线（签名时重算热集对表，抹热点重算全套哈希仍拒）、红线六审计回放（sim 仍超阈无处置／理由纯空话／distinct 而今 L1/L2 现判重／铭牌换装未复审，负例四型自证）；政策修订链 [[superseded]] 冻结历史口径——存量 24 事件 24 包（两历史版本 sp:ca1cd…/sp:3b24…）零追改零重签照绿；AGT 十二条验收考题全过（五重复全进前 3、AGT-03→ONT-22 L5 第一、AGT-01 ∅ 解析失败如实报）；存量公式零指纹漂移。
- D15（上下文种类法，2026-10-26）：上下文主干只加两条，其余下挂成种类数据——CTX-15 `selected(s, t) → declared(kind_of(s))`（小节必有已声明种类）、CTX-16 单元预算与指针（`inlined(s) → tokens(s) ≤ unit_budget(kind_of(s))`，超限则 `pointer(s) ∧ resolvable(ref(s))`，原文进物件库、箱里只放引用＋短预览）；**不立工具法/提示词法/skill 法/AGENTS 法**。种类注册表立 `core/law/context-kinds.toml`（13 种：charter/task/intent/tool-def/tool-result/skill/project-rule/repo-map/snippet/history/memory/handoff-shared/progress-doc；share 和 1.00；标 `uncalibrated-v1`，改行走修订链不许静默加行；校验代码随装配器批）。probe 先于 write：CTX-15 近邻 CTX-05 0.2530、CTX-16 近邻 CTX-02 0.1267，全册最高两两相似 0.2530 < 阈值 0.80，处置事务装上未开火；明知处置（15 vs 13/14/05、16 vs 02/14）逐条记入裁定（工具拒收热集外处置）。`ref`（单指针目标）与 EVI-03 `refs`（引用集）同根共存，记账候清册裁。见证 238/238、Lean 7/7、内核 111/111、符号 0 红、视图 7 本；2 个 D1 包代录签讫；RUL context-probe-1。**装配器代码未写**。
- D16（近邻触发器与装配器，2026-10-26）：①热集改相对口径——`[neighbors]` 去 `sim_threshold`，立 `hot_topk=3`（前 3 名必处置）＋`floor_sim=0.02`（保底线），与相似度器分数尺度解耦，换引擎不重校；每次签至少三条理由（设计代价）。②自愿处置入同账——新事件型 `neighbor_disposition`，只许引用机器近邻清单（前 topk=8）之内、只收 distinct；签后另落一行，热集进 human_signed、自愿进过程事件，一件事一本账。③政策修订链新增 `sp:bf27858ecfa03045`（近邻批首版六件套冻结），校验改为「冻结闭集只许五件套或六件套含 neighbors」两式，人签键容许六键或六键+neighbors（热集空时无处置面合法）。④上下文装配器开立（RUL context-assembler，铭牌先于代码）：`py/context_assembler.py` 按 `context-kinds.toml` 装载（失败关闭）、单元超限转指针（原文留库）、份额装箱丢弃留痕、`ctx_version` 规范形、摘要保引用、交接子集、陈旧判旧（含指针）；六型负例实跑，新立第十九道门「装配」；铭牌 watch=gate:装配。⑤核签夹具 74/74、装配自检 18/18、19 道门全绿。
- D17（eye 批，2026-10-24）：眼睛插座立制（RUL eye-socket，两笔落地）——第一笔插座与三眼：`py/eyes/` 统一接口 `nominate(query, corpus)`＋角色二分（**定排者 ranker 恰一只在役必须确定性——非确定设备注册为定排者＝加载即拒；提名者 nominator 0..N 允许锚定 anchored 录音可回放**），首装三只各一张铭牌（device-plates 追加，spec 写明 role/determinism/cost/落点，watch=gate:核签）：eye-ngram（free/deterministic/ranker——L5 v1 原班迁入行为不变，铭牌 sim:2e2bbd70a9239285 承自 probe 批，自检带「榜与旧口径直算逐字节同」回归件）、eye-scripted-judge（free/deterministic/nominator——剧本演员，同构跨域规则住数据件 fixtures/scripted-rules.toml）、eye-llm-judge（premium/anchored/nominator——openai-compatible 端点借眼提名，端点住配置件默认 http://127.0.0.1:8220/v1 同 runtime providers 接法，模型调用入录音面 generated/model/eye-recordings/ 带响应哈希；端点不可达/报错/预算越限＝自动缺席如实记，probe 永不因借眼而瘫）；配置件 `core/law/eye-policy.toml`（承重配方：默认 ranker/nominators、hot_k=3、floor_sim=0.02、LLM 端点与预算上限、冻结考题路径；指纹＝全文哈希 ep:…、修订链同 signoff-policy；与 [neighbors] 同数双对表——两本账不同数即拒载）；probe 改造：L5＝定排者、热集＝定排者前 k ∪ 各提名者追加提名（去重）、`--eye` 临时换眼（只许在册眼、须含恰一只定排者）、输出记眼睛清单（eye id＋单眼铭牌哈希 np:＋缺席理由闭集）。第二笔冻结考题与审计：frozen-set.toml 四题（FS-1 AGT-13「上下文只记引用」→scripted/llm 须提 EVI-03 且定排者热集不得含、FS-2 AGT-14→定排者榜首须 CTX-10、FS-3/4 纯负例提空热集空）每批全跑（核签门 88 项内：定排者双跑 diff 零＋期望榜、anchored 按录音——不可达时读 fixture=true 夹具证剧本演员代跑通路）；红线六适配（现版包缺 eyes 清单即红、清单缺在役眼即红、deterministic 眼现场重算对表、anchored 眼读录音对表、现算热集含现役提名者追加提名逼重审）；验收两硬标准实录：AGT-13 逼出 EVI-03 进必处置清单（EVI-03 不在 n-gram 前十、sim 0.0560 由提名者钉进热集、缺其处置即拒签）、AGT-14 仍被 n-gram 榜首命中（CTX-10 0.7859 断层第一）；LLM 眼端点不可达全程如实缺席；signoff-policy 零改动（sp:857985d970ac980d 不换版，存量 26 包 26 签零追改）；铁鸟/真机账随 device-plates 哈希换绑重渲（偏差 0）；存量公式零指纹漂移。
- D18：eye-llm-judge 端点借 runtime 配置约定（SIH_* 环境变量优先，政策兜底；契约住 eye-policy source_order，录音记来源）——RUL eye-endpoint。
- D19：eye-policy 兜底端点默认清空（本机私货端口不入仓——8220 是单机配置不是仓资产）；未配置＝闭集缺席「端点未配置」，配 SIH_* 即开眼；endpoint/model 须同空同填。
- D20：Go 套餐真模型首跑收口——专属路径 /inference/go/openai/v1＋x-opencode-session 头＋模型名全小写；eye 超时 10→90s（推理模型实测小载荷 6s）；AGT-13 大考真题三答案齐（n-gram 挂／剧本过／真 LLM 过且多抓 CTX-16、RT-01 两条同构）。用量校准：单次探针 input≈3.9k（全册一次塞入的固有成本）＋output≈3.2k（推理链占九成，可见答案仅~300）≈7.1k/次＝runtime 单任务的 1/5～1/8；会话预算 8k 恰限一刀；瘦身候办：两段式省 input 但丢跨域召回（不建议）、非推理模型/分意器省 output（正解）。
- D21：眼位三级来源 env→本地暗格→政策（仓根 eye-secret.local.toml，git 恒忽略、chmod 600）——钥匙落工作树不落 git，本仓任何窗跑 probe/签包眼自动亮；暗格坏了当没配走缺席闭集。实测：无 env 纯暗格供电，AGT-14 草稿撞墙（L1 字面 CTX-10＋LLM 眼另提 TID-07/GRA-02 两条深层同构）。
- D21 附：SIH_EYE_OFFLINE=1 隔离开关——夹具/自检套此环境网络眼一律缺席（首战实录：暗格点亮真眼后签核夹具发起 90s 真调用炸炉，钩子当场拦下提交）；测试不烧真钱不碰私货，生产路径暗格照常供电（无 env 无 offline 实测 local-file 在场）。
- D22（上下文入账，2026-10-27）：账本只记引用——runtime 新增 `ctx@1`：每轮 `context.assembled` 一条（`ctx_version／ctx_ref／kinds_version／estimator／tokens／budget／sections／dropped／stale`，无正文），正文进物件库；`model.requested` 带 `ctx_version／ctx_ref／input_tokens／token_source`，`model.responded` 带 `output_tokens／output_source`，花费＝输入＋输出逐条相加（AGT-14／CTX-10）。法源侧先动：`runtime/law/agent-runtime.toml` 补 AGT-13／14＋事件闭集＋`[context]` 段（草案，未入册；编号与标签沿用眼睛批冻结考题，注明考题表达式是自造草稿不作法源）；RUL context-ledger 定事件形状、五道复核、token 双记、旧会话豁免、`shared` 字段落点。代码：新增 `sihruntime/context.py` 适配器（调 `py/context_assembler.py`，判据不进口；工具结果机械过滤 v1，超单元预算转指针；请求 history 只给过滤结果或指针）；engine 每轮装配并入账；gateway 入／出 token 分记、预算按两段算；policy 强制 `budget.context_tokens`（CTX-14 预算须声明）；agents.toml 补四张工牌上下文预算（未校准 v1）。复核：`replay` 五查（配对／引用可取／种类在册／丢弃留痕／花费不越）；旧会话（无 `ctx_schema`）豁免。runtime 自测 29 全绿（新增正例 3＋负例 5＋指针 1）；19 道门全绿。限度：无真分词（`est:chars4@1`）、机械过滤 v1、无委派步骤故 `shared` 未执法、C3 未跑。
- D23（代理运行时法入册，2026-10-27）：`runtime/law/agent-runtime.toml` 草案走正门入册 `core/mathematical-model/agent-runtime.toml`（第 8 本，13 条）——probe 先行（含眼睛面）→ 撤 AGT-09（与 EVI-02 同断言，重述非新事）→ 归一七处（AGT-01/02 改 `declared`、AGT-03 派生 ONT-22、AGT-04 改「版本须入账」派生 CTX-04、AGT-10 用存在量词签人、AGT-11 立 `committed`/`signed_tree`、AGT-12 立 `push_tool`）→ 13 草稿干跑全过 → `--write` 出 13 包 → 逐条处置（62 条 distinct，全文进台账）→ 人签 13 包（台账 39 人签、审计 13/13 零红）。新符号 19、新词 5（代理/章程/委派/轮次/撤销）、材料断言 13、见证 39 例（277/277）。本批揪出并修两个工具面真 bug：①审计/收签的「确定眼双跑」误把锚定 LLM 眼现场重跑（热集不可复现、审计必红）——改为现场只开确定性眼、锚定眼按录音对表；②`write_draft` 把 `assign` 数组写成字符串——改为按类型序列化（AGT-03 批内回滚重入）。冻结考题组夹具改用未入册编号 AGT-91/92（原 AGT-13/14 已入册会判成 D2）。撤 `runtime/law/` 整目录，README 留一行指针「runtime 读法、不带法」；RUL agent-runtime-enrolled。Lean 8 本全绿、内核 124/124、视图 8 书、19 道门全绿（提交后自洽）。

## 2026-12-15 现状补记（主干 624ab7f0）

- 迁移重构收口：目录按 `core/paths.toml` 键表现位（法源 `core/`、设备 `toolkit/devices/`、引擎 `engine/`、引导件 `py/`、生成物 `generated/`）；提交门恢复并挂上——`core.hooksPath` 指 `toolkit/devices/hookgate/hooks`，普通提交缺核签包即拦，生成物续鲜随门走。
- R43 检索模型书入册：`core/mathematical-model/retrieval.toml` 立 RET-01..08（检索单元闭形、查询规范形幂等、命中回指、排序确定、截断留痕、单元唯一、索引可重渲、五口同形）；总览视图出检索书节；W30/W31 落检索返回面（count／total／truncated／form／fallback／sha16／line_text／total_seen）。公式书与执法登记仍为 pure_law、候行为钉接门。
- R44 上游缺陷修复：E1 验收看内容；E2 前序 note／脚本 stdout 进上下文；E3 超时如实标注（curl 超时／无返回）；E4 剧本占位只降级不交付。
- R45 chat 面接入 context-first：token 预算＋指针卡＋dropped 四字段＋context-kinds 真装配；E2／E3／E4 保持；收尾批读数 466 件／6825 例／失败 0。
- 2026-12-15：master 快进 624ab7f0 并推送 origin（origin/master 同尖）。
- 搜索工具修复线 R46-W37／W38／W39 在建，未并入主干（如实记「进行中」）。

修订：2026-12-15（R46-W40 只追加本节，既有正文未改；本件为规划冷档，非法源）。

## 2026-12-16 现状补记（RET 执法钉收口）

- 检索族执法钉：R50-W72 在真机运行时门既有 pin 文件 `tests/acceptance/runtime-sihruntime/test_mvp.py` 末尾追加 `RetrievalPins`（13 例：RET-01／RET-02／RET-04／RET-05／RET-06／RET-07；全件 48 例通过、失败 0），登记册六行转 `enforced`（挂裁定 `core/law/rulings/retrieval-enforcement-pins.md`，watchers 增「真机运行时」）；RET-03／RET-08 仍 `pure_law` 候补行为钉。
- 搜索工具修复线 R46-W37／W38／W39 行为面已在树（56 例通过）并由上述 pin 接入门；W38 补上 webindex 可重渲面，RET-07 旧 broken／deadline 注记清账。
- 未改 `core/law/gate-wiring.toml`（已签政策面；钉走既有 pin 文件路线）。

修订：2026-12-16（R50-W72／RET 执法钉收口；只追加本节，既有正文未改；本件为规划冷档，非法源）。
