# 候办账（sihankor）

全量未了事项，随批结算。来源：2026-10-20/21 会话。

## 高优先（真窟窿，与自动化无关也该修）

- [ ] 设备孤儿待裁（2026-10-24 scaffold 批立孤儿门后如实报出）：transcriber（法源侧工具，誊写门每批实跑盯它）与 independent_verifier（铁鸟证据件，网关以 verifier 身份每批实跑、非 plan 步）两件在册铭牌未被 plans.toml 任何组件引用——覆盖门「铭牌必有考卷」红（AUD-02／AUD-05 设备面执法＋节律六），候人签裁定。处置选项：(a) 修门判据认「被某道门／网关实跑」也算考卷（宽口径，需人签）；(b) sealed=true 封存（语义不符：两件皆现役，不建议）；(c) 接最小任务进 plans.toml（plans 文法不支持「组件作输入」，independent_verifier 接线需扩文法；transcriber 非流水线设备，语义不符）。裁定前覆盖门保持红＝fail-closed 如实态。
- [x] 判重加「自由变量按出现序归一」第二规范形——改自由变量名可骗过查重造成双身份（红队 #1）（2026-10-22 已修，RUL dedup-and-replace：canon_free 纯函数＋注册/干跑双面拦，身份派生零改动，存量 85 条扫出零等价对）
- [x] 同名覆写防护（红队 #3）（2026-10-22 已修，RUL dedup-and-replace：修法定格为在册 fact_id 一律拒 FACT_ID_EXISTS＋事件落账，不开 replace 覆写道——换内容走 rebases 申报路；另加 identities.tsv 逐条对回账本事件链的对账门＋篡改夹具）

## 回溯闭合执法面（structure-and-rt 立法已入，执法候办）

- [x] 存量公式补誊材料锚（实数 42 条＝M-048~089；不设永久豁免清单）（2026-10-22 清账核证：1ef9286 补誊批落；程序核数 85/85 公式全有材料锚、存量 42 条全被锚住，coverage「未覆盖新增 0」、通道门 replay 绿）
- [x] 渲染器加回指列（RT-02/03/04 的输入）（2026-10-22 执法批落：模型索引 model-index.md 每条公式行印材料断言号 ←M-xxx、多条逗号并排、无锚印 ←∅，tide_poc 的 render_index 随渲，照 D 三规矩——两渲字节同、只读材料册不回流、无锚印 ∅ 不编造；现状 85 条全有锚、回指共 86 条。原口径「每句人话印 ←F←M」只落了模型索引面，人话视图另留条）
- [x] 人话视图回指候 view.py 扩展（2026-10-24 阶段一批 B 落，RUL view-template：视图模板升格为法源侧数据件 core/law/view-template.toml——章节顺序／标题／槽位闭集住模板件、加载即验失败关闭、坏模板负例六型每次运行自证；总览 HTML 每条公式行印回指列 ←M-xxx（无锚 ←∅、存量印存量），新增材料册一节列断言原文／词／处置／落点，公式行与断言行锚点互链 f-⇄m-；源行印 identities＋模板双指纹）
- [x] 合拢检查器（2026-10-22 执法批落：py/rt_check.py 纯函数四检照 RT-02/03/04/05 口径——覆盖〔derived 断言必有回声，静默丢失即红〕、无走私保守版〔断言 terms 字段对词册；符号对表归符号门不重复立〕、回指可解〔索引 ←M-xxx 指空即红、行缺回指列亦红〕、新鲜〔claim 悬空即红〕；接 gates 第十二道门「合拢」，读已发布索引面执法——索引未随渲本身即红；负例夹具七型各证红＋盘上篡改证红。原口径「进加载器」落为独立门；「签核包覆盖对照节」并入下方 build_packet 候补）
- [ ] 切词器接线 nomenclator（2026-10-24 阶段一批 C 落誊写员 v1（RUL transcriber-v1：口述→草稿→人签落册跑通，纯机械不接 LLM，铭牌 core/law/device-plates.toml 按 NPL-01 三格造册）；切词面 v1＝对 terms.toml 机械匹配，接 nomenclator 语义切词候后续批）

## 核签自动化（多代理合议产出；D0 骨架已落＝RUL signoff-d0）

- [x] 风险分级 D0～D5＋classify 纯函数（判据住配方）（2026-10-22 骨架批：判据全住政策件 core/law/signoff-policy.toml——机械信号词表闭集与代码双面绑、每档 all_absent／any_present 按文件罗列序 first-match、处置闭集 auto／packet／ruling、未命中从重；py/signoff.py 的 classify 只求值。D2～D5 ruling 门流程候后续批：档位判据已立，流程未建）
- [x] D1 packet 收签流（2026-10-24 首飞前地勤批落，RUL preflight-screws §三：signoff.py sign/reject 子命令落 human_signed/signoff_rejected 事件——带 policy 引用与 prev 链、无时间戳无随机、一包一决；政策 event_kinds 扩两员（政策修订走该裁定）；红线三→五（老包无签且非本批新建红＝git HEAD 机械判据、签事件指空红）；存量七包补签＋本批两包同批签讫；与 transcriber --sign 材料侧事件同构不同账（一记断言转移、一记包裁决，两侧各记各的））
- [x] 签核包 build_packet 补全（2026-10-24 阶段一批 A 落，RUL signoff-packet：五件套＝变更清单／波及闭包（tide_poc.affect 正向消费者闭包）／查重比对（canon／canon_free 双规范形）／人话 lint 逐条／RT 四检（调 rt_check 四检面）；字段闭集住政策件 [packet] 段与代码双面绑；intake --write 落盘自动产包进 generated/model/signoff-packets/；红线三扩面包文件四查（字段闭集／五摘要重算／packet_hash／content_hash），篡改包内任一字段必红其一——负例六型各证红）
- [x] 政策件 signoff-policy.toml＋auto_signed 事件（带政策哈希＋包哈希＋签前账本头）（2026-10-22 骨架批：政策哈希＝全文哈希机器派生、不写字面量；包哈希绑事件体可重算；签前账本头＝prev 链；台账 core/law/signoffs.ndjson append-only、无时间戳无随机）
- [x] 大潮审计三条红线：无政策引用的签／引用过期政策版本／非 auto 档出现 auto（2026-10-22 骨架批，进 gates 第十一道门「核签」：判据——auto 档集合、每档容许变更种类、事件种类闭集、政策指纹——全从政策件读入，代码只求值；原「D4D5 出现 auto」按政策口径改为「非 auto 档出现 auto」，现行＝D0 之外全档）
- [x] 签核包近邻节＋近邻处置事务＋审计回放（2026-10-24 probe 批落，RUL probe-layers：build_packet 六件套之六 neighbors＝py/probe.py 五层漏斗 L4/L5 合并 topk=8（阈值 0.80 住政策件 [neighbors] 段）；sign 扩 --neighbor 处置三值——distinct（理由地板检查）全文进 human_signed、withdraw 落 signoff_blocked_neighbor 中断提示先撤草稿、escalate 落 neighbor_escalated 包转待人裁红线四豁免；注入防线＝签名时重算热集对表（抹热点重算全套哈希仍拒）；红线六审计回放＝与当前重算对表（无处置／纯空话／后来真重／换装未复审四型负例自证）；政策修订链 [[superseded]] 冻结历史口径——存量 24 事件 24 包零追改零重签照绿）
- [ ] 待人裁面（escalate 后果）报数扩展：本批 stats 报数（signoff check 的 neighbor_escalated 计数），guide/coverage 面候后续批（RUL probe-layers §七挂账）
- [ ] L5 语义近邻 v2：分意器换装（真分词＋词向量面替换字符 n-gram 代班）——接口已可插拔（插座化后＝换 eye-ngram 实现或另立 ranker 眼＋换规格串，铭牌随换审计自动对表）（RUL probe-layers §四＋eye-socket §六）；换装批须复审存量带处置事件的近邻面
- [ ] LLM 眼真跑记录音一次（2026-10-24 eye 批立）：eye-llm-judge 端点 127.0.0.1:8220/v1 当批不可达＝全程如实缺席，录音面只留四份 fixture=true 夹具证（剧本演员代跑通路）；候端点上线首跑记 live 录音（fixture=false），此后同查询响应漂移即红（重录走裁定）。
- [ ] 剧本规则扩员（2026-10-24 eye 批立）：eye-scripted-judge 同构跨域规则现两条（只记引用→EVI-03、花费复算→CTX-10，住 py/eyes/fixtures/scripted-rules.toml）；扩规则＝改数据件随裁定，冻结考题组盯住既有期望——改规则不改考题即红。
- [ ] cheap 成本档未用（2026-10-24 eye 批立）：成本档闭集 free/cheap/premium，首装三只用 free/premium/free；候第一只 cheap 眼（如本地小模型）落档。
- [ ] 其余红队绊线：LLM 判官只吃 canon 文本＋冻结样本防漂移；每批事件数硬上限；rollback 计数事件；缺 gloss 与陈旧超 N 批红计数

## 模型侧欠账（裁定里已记账的）

- [ ] ONT-05 叶子法复查（等价／无消费者双刀，下次清册全册扫）
- [ ] pure(x) 正式定义（候组件层）
- [ ] 表示层公理缺口（ONT-06/07/08 就近挂靠 AX-CANON-SUBSET）
- [ ] THM-04 的 C→Comp 可选改名；THM-03 derived(gloss,version) 与 derived_from 词根撞名（候办不动存量指纹）
- [x] ONT-10／ONT-11 组件构成入册（2026-10-22，材料锚＋见证已挂）
- [x] 隐边 TID-03→AX-GLOSS 看一眼（2026-10-22 清账核证：测试夹具残留，非真依赖——TID-03 本位 axiom_context 只有 AX-PAIRING/AX-HASH；该边只在 tide_poc 自测里生成、验完即删，源码注释明言「假边只作自测输入，不留在可重放的账本里」）
- [x] AX-ORPHAN-DEMO 处置（2026-11-07 退役，RUL orphan-axiom-retirement；孤儿检测改内存夹具）

## 大件（方向已定未动工）

- [x] 组件层运行时（网关执行、设备契约、验收谓词）（2026-10-24 阶段三第 2/3 条落，RUL iron-bird-env：铁鸟环境＝七件设备按铭牌实现带自证＋两件组件按 ONT-10 装配＋网关唯一组合点执法（ONT-03/04/15/16/17/22/23＋TID-03/04）；PCM 常驻监测双侧对照进 gates 第十四道「铁鸟」门；首轮回炉（实现漂移型）五步全留痕复验归零；PoC 限度＝效应件读夹具非真 IO、clock_pair 读夹具双源，法源侧零改动零指纹漂移）
- [x] 证据族入册（预研件 §2.6：证据独立于状态、生产者不得自证）（2026-10-24 阶段三第 1 条落，RUL iron-bird-laws：建书 evidence.toml，EVI-01 三值判定／EVI-02 生产者不得自证／EVI-03 状态只存引用经通道入册；预研件非法源只作来历，改写成解析器子集口径，锚 AX-PAIRING/AX-HASH）
- [ ] 呈现派生面公式化（Mermaid／严格文档的 D 三规矩入册）
- [ ] 意图层续入册（首批已落：intent.toml 建书、INT-01～06 经 intake 通道入库、RUL intent-entry 已签，26091d4 批落；余项＝识别侧原语与导出件续批入册）
- [x] Rust 核心（2026-10-24 阶段四落，RUL rust-core-v0：运行时内核 v0＝设备七件照铭牌＋网关唯一组合点执法＋账本哈希链逐字节复刻＋PCM 执行，rust/sihankor-core；同一夹具、同一装配册，Rust 账本与铁鸟 Python 账本逐事件哈希一致且整本逐字节一致（4 任务 52 事件偏差 0）；对表执法面 py/ironbird/crosscheck.py 进 gates 第十五道「真机对表」门；身份派生与公式解析暂留 Python 法源侧候 v1）
- [x] Rust v1 判卷机核心（2026-10-24 阶段四 v1 落，RUL rust-core-v1：分词／解析（与 Python 完全同一优先级与结合性）／α-归一渲染＋canon_free 第二规范形／身份派生（content_parts/derive_identity/ctx_version/公理版本——身份＝si:＋sha16(canon ‖ ctx_version ‖ 排序后上游身份)，分隔符 "|"）移植 rust/sihankor-core（lex/parse/alpha/identity 四核心模块＋boundary 进界面 law_in/json_in 零新外部 crate＋bin kernel-parity 全册重算带源哈希）；**权威不翻**——身份计算权威仍是 Python 法源，Rust 只证逐字节一致（Rust 算出不一致先假定 Rust 错，翻权条件候另一裁定）；验收＝第十七道「内核对表」门 py/kernel_check.py——95 条身份与 identities.tsv 逐行逐字节 diff 零差、向量面 cargo test 50 例全绿（kernel-vectors.json＝Python 实跑产出：95 公式双规范形＋content_parts 原串＋9 公理版本＋512 组 ctx_version 正逆双喂＋退人档 3 例）、双跑确定性＋新鲜度；负例双证（Rust 占位名漂移注入门红三路、向量篡改不新鲜红）；语法扩展双侧同批纪律预立（单侧扩即红）；本批零分歧、语法零改动、公式与公理零指纹漂移）
- [x] 首飞前三螺丝（铁鸟批与总汇报挂账三缺口）（2026-10-24 落，RUL preflight-screws：①ONT-24 纯设备不缩小不确定度（只立下界不立传播公式，unc 扩册）经通道入册，值带 unc 槽随流传播、网关 dev.record 前断言违者拒记，Python／Rust 双侧同步、第十五道门对表 56 事件零偏差逐字节一致——收口 RUL iron-bird-env §五「不确定度只入账不传播」缺口；②EVI-04 验收吃证据入册＋新设备 independent_verifier 独立复算自夹具期望面（不调被验组件）产三值判定、账本事件闭集五型→六型（evidence 只存引用）、gate 吃证据（无证据或非 pass 不得过）、PCM 报告证据节、负例双证（自证拒 EVI-02／指空红 EVI-03）——收口证据族执法面缺口；③D1 收签流见核签自动化节。词册补不确定度；存量公式零指纹漂移 92→94 只新增）

## 上下文管理（立法已入，执法候办）

- [x] 上下文管理 14 条经 intake 入册（CTX-01～14；词册/符号/见证/Lean/视图/内核对表全绿；14 个 D1 包签讫；RUL context-entry，2026-10-26）
- [x] 上下文种类法两条入册（CTX-15 小节必有已声明种类、CTX-16 单元预算与指针）＋种类注册表 `core/law/context-kinds.toml`（13 种、未校准 v1；2 个 D1 包签讫；RUL context-probe-1，2026-10-26）
- [x] 上下文装配器设备 v1（2026-10-26）：NPL-01 铭牌＋按 `context-kinds.toml` 装载（失败关闭：未知 kind／份额越界／单元预算≤预览／untrusted 无复核即拒载）＋单元超限转指针（原文留库、卡带 ref／size／preview／trust／version）＋丢弃留痕＋`ctx_version` 规范形＋摘要保引用＋交接子集＋陈旧判旧；六型负例实跑，门「装配」；RUL context-assembler
- [x] 上下文入账（2026-10-27）：runtime `ctx@1`——每轮 `context.assembled` 只存版本／引用／逐节账（正文进物件库）；`model.requested` 带 input_tokens、`model.responded` 带 output_tokens，花费两段相加；`sih replay --check` 五查（配对／引用／种类／丢弃留痕／花费）；旧会话豁免；RUL context-ledger
- [ ] 装配器接真分词与计量面（换 `estimator` 铭牌，旧账按原铭牌读）；指针展开超预算的二级裁剪规则
- [ ] 子代理交接 `shared` 字段执法（随委派批 AGT-05；本批只定字段位置）
- [x] 近邻触发器改相对口径（2026-10-26）：热集＝每条近邻前 `hot_topk=3` 名必处置＋`floor_sim=0.02` 保底线，与引擎分数尺度解耦；每次签至少三条理由（RUL probe-trigger-relative）
- [x] 自愿处置入同账：`neighbor_disposition` 事件型（同 ledger），只许引用机器近邻清单（前 8）之内、只收 distinct；能自愿不能自编对象
- [ ] 校准 `hot_topk`／`floor_sim` 取值：候真会话与 C3 语料回来走修订链再校（结构不动，只调数）
- [ ] C3 对照实验：C vs C3（同治理，只加上下文管理）；主指标修复率／tokens／无效读取／首轮命中
- [ ] 2×2（网关×独立验收）与更多有效陷阱（候上下文设备批后）
- [ ] Rust 编排/上下文移植（候语法双侧同批裁定；法源侧未定形前不动）

## 代理运行时法（已入册）

- [x] `runtime/law/agent-runtime.toml` 经正门入册 `core/mathematical-model/agent-runtime.toml`（13 条；AGT-09 撤；13 包签讫；见证 277/277；RUL agent-runtime-enrolled，2026-10-27）
- [x] `runtime/law/` 撤除，README 留指针：runtime 读法、不带法
- [ ] 子代理委派与 `shared` 交接口径落地（随委派批；本册 AGT-05 只立工具面不扩权）

## 公理升格（axiom-upgrade 裁定待签；分诊账随批落盘）

九条公理分诊（升格＝provenance 从立法裁定锚换成证明证书锚，语句不动则零指纹波）：

| 公理 | 分诊 | 说明 |
|---|---|---|
| AX-APPEND | 可升格 | 追加不可逆（¬∃d. d(append(L,e))=L）是结构归纳可证题；试金石首选（Lean 文件另一代理并行在做） |
| AX-GLOSS | 可升格 | hash(pair(Phi,G))=hash(Phi) 在理想哈希模型内可证 |
| AX-ORPHAN-DEMO | 已退役 | 演示孤儿，2026-11-07 出册（RUL orphan-axiom-retirement）；升格与否随之失效 |
| AX-ALPHA | 半升格 | α-不变性性质可证（实现面已由 prop_tests 测）；q0,q1 记法选择永留 |
| AX-CANON-SUBSET | 半升格 | 可解析性对子集封闭性质可证；解析器子集边界是选择永留 |
| AX-REP | 半升格 | 可逆／幂等两律可测可证；闭包半句永留立法（layer-split 裁定） |
| AX-PAIRING | 候定 | 息消配对是运行时账本性质，需运行时不变量（候组件层运行时） |
| AX-LEX | 候定 | 封闭词表执法需运行时切词对照 nomenclator（候接线） |
| AX-HASH | 不升格 | 抗碰撞是密码学假设，不是定理；证明锚永远给不出 |

三档路线：

- [x] 现在做：分诊账（本节）＋性质测试 `py/prop_tests.py`（AX-ALPHA 真语料 42 条换名测试 10 测 32 跳＋AX-REP 三律样本 32 检；注明测的是实现不是理想）
- [x] 随试金石立：证书 schema 挂首证、CI 验货门转执法（2026-10-22 清账核证：c96b042 首证挂接——AX-APPEND.toml provenance 带 certificate 指针与 sha256；Lean 门 certificates.py 进十道门常绿；77102f3 入库自动跑 Lean）
- [ ] 候核心冻结：其余可升格公理 Lean 化铺开（AX-GLOSS）；AX-PAIRING/AX-LEX 运行时不变量入遥测；半升格三条挂性质测试证书（证据档）

## 入库通道测试抓到的洞（2026-10-22，已修）

- [x] 符号闸只查名字在不在，不查元数与种类：`M(h,task)`（论域记号当二元函数）、`I = …`（论域记号被重定义）曾能溜过。已补：元数对表、元语言记号禁止调用、定义目标禁撞论域记号。
- [x] 干跑与写回面脱节：`INT` 前缀干跑 PASS、`--write` 才崩。已补：前缀归宿前移进检查面（BOOK 无此本即拦）。

## 真跑修复批候办（live2 现场三发现，2026-11-13 记；修法已落见 law/live-fix 批）

- [ ] ft10dv2 质检闸「函数＋测试」型压线误拦面：判据只看子命题 vs 本命题复述对，不知道另一半（补测试锚点）已被兄弟锚点覆盖——「加函数＋补测试」意图的函数锚被压线判 same 扣留（现场读数：logit 1.2715〔phase1〕／1.4639〔phase1b〕vs t_hi 1.2304，都在阈上一线）。救回道已通（live2 修复批一：扣留记录带落点、救回原样带回），误拦本身候裁：(a) pair-aware 判据（候选批整体过闸、兄弟锚点互证不复述）；(b) 阈值校准（t_hi 上调需重算判例面）。两路都动判据＝须走裁定。
- [ ] 上下文压缩面候立项：live2 phase2 真跑 39 轮、平均每轮 prompt 约 1.2 万 token 无任何压缩（历史工具结果全文回灌），80 万 token 预算耗尽＝终因——task_done 被 AGT-03 拒一次后已无预算重交（修复批二把形状示例写进工具说明降低再犯率，压缩面本身未动）。候：history 工具结果指针化（超限转 artifact 指针卡）＋每轮装配预算上限，批 44 的投递时现算先例可复用。
- [ ] exec.audited A1 红字两条（live2 phase2 现场）：`A1 缺字段／类型不对：read_file.effect`＋`分母判不了（无 effect 自述且无冻结表）：read_file`——疑与非默认 engine-root 路径有关（live2 跑在 generated/live2/phase2/engine-root，冻结表/effect 自述的解析落点可能按默认根找）。候：exec_audit 的表解析按会话 engine-root 现读＋负例（非默认根下 read_file 面判得出分母）。
- [ ] 预算口径疑似 prompt 双计（live3 现场，2026-11-13 记）：账本花费＝Σ请求输入＋Σ响应总量（响应总量或含 prompt/cached）——与 AGT-14 花费＝装配 tokens＋responded tokens 的口径对表；live3 现场等效预算≈名义 0.6 倍（802,338 vs 名义 80 万即熄火）。立查不改。
- [ ] 标定数字未校准清单：recreate 预算 1.2M／催交起始轮 1／验收打回上限 2（打回重试批，2026-11-13）——均单题单模型读数，bench 题库多样化后须重校（挂 uncalibrated-v1）

## Linger 蒸馏线候办（2026-11-20 记；当批已落地 LSE-07/08＋MEM-07，合并见 940d70d/731c758；总纲＝research/linger-distill/00-DISTILL.md）

- [ ] 退人节点线·总锚（2026-11-21 收拢：全链一张纸＝experiments/research/defer2model/00-LINE.md——分工与零依赖消费口径、数据攒法与双律分家、漂移四哨兵、各尾巴触发条件全在彼件；**L0 终版方案 v2 已出**（redblue 打磨）＋批 A 施工完成验绿（agent-framework 分支 law/shadow-tier-a c6efa4c，考题 24/24＋全量 902 绿，判据面 sha256 三件已钉线总纲）＋**跨仓收稿面已修通进 master**（profile 批＋补笔接线批两笔落地）＋**合并悬置只剩时机闸**（agent-framework 主检出在途 49 行，收讫后重跑 collect 即合并）；预研件正本＝research/RESEARCH-DEFER2MODEL.md）
- [ ] Linger 静默参数进定时器实装批（EVC-06 已立声明面、执行器候批；同源当日去重已同构吸收进 evolution-policy [patrol].dedupe；静默窗/入侧日额届时作参数非律——用户裁定：权责不降格为旋钮）。**P1 用例（2026-11-21 用户问询裁定方向，接触发面批 93e4f4a 已落地的 watch）**：施工收稿→collect 机械验收→全绿自动合并→有红退人，全链可入自旋域自动跑——EVC-03 判据全满足（本地合并可逆/验收链机械/不触四口/绝不自动 push 已是法），翻案率超线走章程降级线回人批；挂法＝施工完成事件→watch→投事件→巡检→自动 collect（候选办排期，候用户令）
- [ ] 「一次一批」批复消费（审批升级已裁归信息洪流覆盖不单独立法；现况批复按 args_hash 永久有效——纯登记，有批复挪用实证再启）
- [ ] MEM-07 手改文件面防护（本断言只覆盖重写路径丢条目；手改账本文件本身不可见——文件是唯一账本，候账本外挂批）
- [ ] 队列容量校准候数据＋外发 scope 开位候外发机关立项（LSE-07/08 遗留：lease-policy [queue] 缺省标未校准 v1；[consume] scope 闭集现只开内部消费）

## 触发面批候办（2026-11-21 记；法源批 d850284＋执法批 93e4f4a 均已落地——引擎自主唤醒闭环全通）

- [x] 触发面执法批（2026-11-21 清，93e4f4a）：两本账写入面＋watch/timer/watchdog 三执行器＋行为钉 test_timer_only_emits_event_never_starts_run＋考题十一道＋REQUIRED_SECTIONS/_check_watch 扩＋cli-registry 接线＋Linger 静默参数面——master 实跑 `evolution watch --once` 绿（静默时段降级 recorded-only 即预期行为）
- [x] 存留裁定债（2026-11-21 清）：三份 RUL 冷档补落 rulings/（lesion-law/health-law/evolution-law，均待签态照政策件授权链如实记）；tide_poc 57/58（余一条＝基线既有红）
- [x] HANDBOOK 渲染器归属（2026-11-21 清，误报）：渲染器在 runtime/sihruntime/handbook.py（sih handbook 调用）；`handbook --check` 实测绿＝一致——触发面批 session2 报「无渲染器」系误报，考题面在 taskbook collect 补笔步常驻
- [ ] 触发面遗留随批登记：常驻 watch 进程监管归宿主（候运维批——`--loop` 形态已在，缺进程拉起）；观察面扩员（文件面 git 事件/外部源）候批；防抖窗/心跳/追发上限校准候数据；watch 多实例竞争候批（现单实例）

## 清账记录

- 2026-10-24 eye 批（RUL eye-socket，两笔落地）：眼睛插座立制——第一笔 `py/eyes/`（统一接口 nominate(query, corpus)→[{fid,score,why}]＋角色二分：定排者恰一只必须确定性〔非确定注册即加载拒〕、提名者 0..N 允许锚定）＋三眼首装（eye-ngram＝L5 v1 原班迁入行为不变〔自检带榜与旧口径直算逐字节同回归件〕、eye-scripted-judge＝剧本演员规则住 fixtures/scripted-rules.toml、eye-llm-judge＝openai-compatible 借眼提名录音入账）＋配置件 core/law/eye-policy.toml（指纹＝全文哈希、修订链同 signoff-policy、与 [neighbors] 同数双对表不同数即拒载）＋probe 改造（热集＝定排者前 k ∪ 提名追加、--eye 换眼、眼睛清单记缺席）；第二笔冻结考题组 frozen-set.toml 四题每批全跑＋红线六适配（缺 eyes 清单红、清单缺在役眼红、确定眼现场重算对表、anchored 读录音对表）＋裁定 eye-socket.md。验收两硬标准：AGT-13 逼出 EVI-03 进必处置清单（EVI-03 不在 n-gram 前十，由 eye-scripted-judge 追加提名钉进热集，缺其处置即拒签）、AGT-14 仍被 n-gram 榜首命中（CTX-10 0.7859）。LLM 眼端点不可达全程如实缺席（录音面留四份 fixture 夹具证）。signoff-policy 零改动（存量 26 包 26 签零追改）；铁鸟/真机账随 device-plates 哈希换绑重渲（偏差 0）；公式公理零改动零指纹漂移（replay 111/111）。新留候办＝LLM 真跑记录音、剧本规则扩员、cheap 档未用（上方三条）。

- 2026-10-24 CLI 批（RUL cli-registry，两笔落地）：CLI 注册表立制——core/law/cli-registry.toml 承重配方数据件（仓内 23 件 CLI 全数在册＋runtime 指针行 scope="runtime" 未收编，他窗在制不碰）＋共享加载器 py/cli_registry.py（sih／gates／guide 三方同一读法，键闭集校验失败关闭）＋sih 薄壳 py/sih.py（名→注册表转发、参数原样、退出码透传、未知名 2、无参即清单——壳里零私设规则）＋GATES 单一事实源（gates 表改「门名·注册表命令名·固定参数」三元组、路径运行时解析；门与册双向对齐查四型红＋内存负例三型自证；coverage 值守面 gate: 门名真身正则随 GATES 改形机械适配，判据不动）；第二笔 guide 自报 py/guide.py（三层：事实层全机械抽取现数／模板层 core/law/agents-template.toml 指路不抄原文／渲染层双模 --json）＋第十八道「自报」门（册盘对表＝册外幽灵 CLI 即红、usage 机械抄＝改头注释首行不同批改册即红、AGENTS 新鲜度＝手改即红；负例四型自证）＋仓根 AGENTS.md 生成物化首渲进 git（头标勿手改、数字渲染时现抽重渲即换血、渲染不回流＝AGENTS 不进自己的地图）；门数十七→十八；负例实跑记录：翻 in_gates→对齐查红、改 path→门跑失败红、AGENTS 篡 95→96→新鲜度红、幽灵 py/zz_smoke.py→册外红，验毕全还原 git diff 净；存量公式与公理零改动零指纹漂移（identities.tsv 未动、replay 对上）。新留候办＝runtime 收编并子命令化（远期走裁定）、同名 CLI 双门引用（对齐查现禁候裁）。
- 2026-10-24 阶段四 v1（RUL rust-core-v1）：判卷机核心移植落地——crate 扩五模块（lex 分词／parse 解析／alpha 双规范形／identity 身份派生＋全册重算／boundary law_in＋json_in 进界面）＋bin sihankor-kernel-parity（读六本模型书＋九件公理册，重算 95 条身份与公理版本，出 rust-identities.tsv 带源哈希）；**权威不翻**（身份计算权威仍是 Python，Rust 只证逐字节一致；先假定 Rust 错纪律写进执法面）；向量件 py/kernel_vectors.py 实跑产 generated/model/kernel-vectors.json（95 公式 tier/canon/canon_free/content_parts 原串/identity＋9 公理 version＋512 组 ctx_version 正逆双喂＋退人档 3 例＋公理版本退人半边 2 例），Rust tests/kernel_parity.rs 逐条断言；cargo test 51 例全绿（lib 42〔v1 新 22〕＋kernel_parity 7＋parity 2）；第十七道「内核对表」门 py/kernel_check.py（构建＋重算 95/95 逐行逐字节零差＋双跑确定性＋cargo test＋新鲜度）；负例双证（Rust 占位名 q→Q 漂移注入→门红三路 67 行不一致＋不新鲜＋测试 3 败；向量 canon 篡一空格→新鲜度红）；gates 十七道全绿口径；语法扩展双侧同批纪律预立；本批零分歧（Python 实现与 Lean 证书规格无不符）、零语法改动、公式与公理零指纹漂移。新留候办＝翻权条件（连续多批绿＋向量随批扩＋真需求＋人签裁定）、非 ASCII Nd 数字复刻边界（语料零例，报错不猜）。
- 2026-10-24 阶段四（RUL rust-core-v0）：真机 Rust 核心 v0 落地——crate rust/sihankor-core（lib sihankor_core＋bin sihankor-pcm；模块 ledger／devices／gateway／pcm＋boundary 防腐层，外部 crate 只 toml 0.8＋sha2 0.10 且只出现在 boundary；核心自有类型）；哈希复刻逐字节（canonical JSON 复刻 Python json.dumps 串法、sha16 同式、浮点 Python repr 口径带域守卫、命中位置按码点、\s 集＝Python re 全集）；cargo test 16 例全绿（含 tests/parity.rs 对盘上铁鸟账本整本逐字节对表）；对表首跑 4 任务 15 台次 52 事件偏差 0、双源账本头同（2c6d05eb）、整本字节一致；负例双证（盘上 rust-ledger 篡改红、Rust search_keyword 漂移注入红——T4 步 3 八条偏差逐位点名）；gates 扩第十五道「真机对表」门；新留候办＝身份派生候 v1（ROADMAP 阶段四验收行「身份」项）、意图层扩语法候真机需求、Rust 面装配解析按现形解析（异形件解析期报错，与 Python 拒接判罚通道异形同果）。公式与公理零改动零指纹漂移。
- 2026-10-24 阶段三第 2/3 条（RUL iron-bird-env）：铁鸟环境＋PCM＋首份偏差对照报告＋首轮回炉——七件设备（py/ironbird/devices.py 带自证与漂移变体隔离）、装配册（py/ironbird/plans.toml 两件组件）、网关（py/ironbird/gateway.py）、PCM（py/ironbird/pcm.py）、夹具四件（三卡＋时钟双源）；铁鸟账与回炉账住 generated/ironbird/（生成物随渲提交，哈希链复用 tide_poc 机制）；首跑 4 任务 15 台次零偏差如实写零；首轮回炉（实现漂移型：search_keyword 扫描上界少一）五步入回炉账（注入→抓到 1 哈希偏差＋自证红→归因→修设备→复验归零）；gates 扩第十四道「铁鸟」门；公式与公理正文零改动、identities.tsv 零漂移（replay 对上）；新留候办＝不确定度传播无法源（报缺口不补码）、法源错型回炉演练口径、ONT-02/11 静态扫描面。
- 2026-10-24 阶段三第 1 条（RUL iron-bird-laws）：证据族三条建书入册（EVI-01～03＝M-095～097）＋组件层缺口两条入册（ONT-22 执行必入账＝M-098、ONT-23 验收不过不通过＝M-099）；EVI 前缀入 intake BOOK；词册补证据／见证；符号表新增 10 行；视图模板加证据族书节；铁鸟设备族七件按 NPL-01 预登铭牌（find_card 组件级不入铭牌成例）；存量 87 条零指纹漂移（新增 5 条，replay 92/92 对上）；门禁十三道全绿（正脸一致性以提交后复核为准）。批内两笔：d90bb8d（证据族）＋本笔（缺口补条／铭牌／裁定）。
- 2026-10-24 阶段一批 C（RUL transcriber-v1）：RT-11／RT-12 经 intake 通道入册（M-090／M-091 带见证与词册词条；符号 6 枚入表：disp.pending／disp.signed／disp.derived／disp.move／disp.record／logged）；SCHEMA 升格搬家 core/law/material-schema.md（旧址留指针，执法范围段随迁订正）；誊写员 v1 落地（第一台真设备走铭牌登记门，事件账 core/law/material-events.ndjson）；端到端验收＝三句口述→三草稿→人签一条转 derived（M-092→ONT-10）→replay 无锚不增（0）、留痕事件在账；门禁扩到十三道（加誊写门）。存量 87 条公式零指纹漂移（新增 2 条，replay 87/87 对上）。
- 2026-10-24 阶段一批 B（RUL view-template）：勾 1（人话视图回指候）；公式与公理正文零改动、identities.tsv 零漂移（replay 对上）；负例双证（坏槽位写法加载即红、手改 HTML 一字重渲 diff 红）。
- 2026-10-24 阶段一批 A（RUL signoff-packet）：勾 1（签核包五件套补全）；公式与公理正文零改动、identities.tsv 零漂移（replay 对上）；红线三扩面包文件四查，负例六型（闭包塞假／lint 篡改／四检抹红／身份表换血／basis 篡一字／删件越闭集）各证红。
- 2026-10-22 回溯闭合执法批（RUL structure-and-rt §四候办落）：勾 2（渲染器回指列、合拢检查器）、新留 1（人话视图回指候 view.py 扩展）、改写 1（签核包候补补「覆盖对照」）；公式与公理正文零改动、identities.tsv 零漂移（replay 对上）。
- 2026-10-22 核签骨架批（RUL signoff-d0）：勾 3（风险分级／政策件＋auto_signed 事件／三条红线进第十一道门）、改写 1（签核包留最小面候补）、留 1（其余红队绊线）；台账自查限度（自洽假 D0 在台账内不可证）已如实写进裁定 §四。
- 2026-10-22 逐条核证（本批）：勾 3（存量材料锚／隐边 TID-03→AX-GLOSS 判夹具／试金石首证＋CI 门转执法）、改写 1（意图层）、删 0；核证手段＝git 历史检索＋仓内 grep＋coverage/intake/gates 实跑。
- 旧数作废：「存量 36 条」系补誊前估算，实数 42（M-048~089，commit 1ef9286）。
- 前提作废：「意图层法源位空缺」已被 intent-entry 批（26091d4）取代——intent.toml 建书、INT-01～06 首批入库。
- 冷档指针：`core/mathematical-model/_material/SCHEMA.md` 执法范围段仍写「存量 36 条公式……无材料锚」，系补誊前旧文，与现况不符（现况：全 85 条有锚）；该件属法源正文，本次清账不动，候后批随文订正。
- 2026-11-15 验收环境批（自举工单①重跑随批，真跑实证两断链）：修 2——①验收面登录壳洗 PATH（`/bin/sh -lc` 的 `-l` 重读 /etc/profile 把继承 PATH 洗成系统默认，pyenv python3 变 Xcode 3.9，包线验收两命令导入即崩：套件 845ms 全 E／门禁 39ms tomllib 缺失）＝devices.shell 验收面（inherit_env=True）改 `-c`，模型面 `-lc` 不动；②批 44 [1,300] 钳压 900s 验收窗（requested=900／applied=300 实录，selfhost-bridge law「墙钟钳放宽到 900s」接线是虚的）＝shell 设备加 clamp_high（验收面传请求值），引擎 _accept_window 类别窗（施工类 900s）接全三路验收步（此前只接轮尽自动交卷一路，普通交付两路漏接）。考题四道（runtime/tests/test_accept_env.py：PATH 继承／钳顶=请求值／批 44 回归／窗口按类别）先红后绿全绿；全套 1396 例唯 seat_parity 预存红。新留候办 2——③AGT-21 完整立法候办（验收环境合同入模型书：公式＋材料锚＋见证＋执法登记行，现法源仅裁定叙事＋引擎常量＝法靠注释断链；值本身系用户已批——自举二批 900s＋施工类批「PATH 照实继承」）；④聊天口门自测隔离本机配置（七检「席位缺席回退」在 .sih/keys.toml 在座机器上前提翻转全红＝环境伪红非码病，干净克隆 116 项全绿实证；自测应隔离钥匙文件，预存红 seat_parity 同族）。另：自举考卷 v1 作废复盘一条＝布景撤码走 revert 提交把答案留在考场 git 历史里（建筑工 grep 牢笼即翻出裁定＋实现全文，30 轮勘察零落码 1.5M token），改 fresh-init 单提交布景（考卷 v2 起用）。

## 2026-12-15 对表

- [ ] 检索模型书 RET-01..08 八条在执法登记册仍为 `pure_law`、`upgrade_when = "test-appears"`；W30／W31 检索返回面已落，行为钉仍未落，候接门。
- [ ] RET-07「索引可重渲」登记行注记：执法面只覆盖 `code_index`；`webindex` 侧如实记 broken、deadline W30，候 R46-W38 施工补证（进行中，未并入主干）。
- [ ] 搜索工具缺口：本地检索忽略面／检索单元字段（R46-W37）、websearch 归一／去重／排序兜底（R46-W39）在建，未并入主干。
- [ ] 静态项目文档（`README.md`／`docs/ROADMAP.md`／`docs/BACKLOG.md`）不在潮汐事务、也不在机械投影覆盖面，需随批人工对表（本单补记）。
- 生成物与机械投影（`AGENTS.md`／`generated/handbook/HANDBOOK.md`／`generated/view/index.html`）已验新鲜（三条 `--check` 一致），勿手改（对表记录，非未了项）。

修订：2026-12-15（R46-W40 只追加本节，既有正文未改）。

## 2026-12-16 对表（RET 执法钉收口）

- [x] 检索模型书 RET-01／RET-02／RET-04／RET-05／RET-06／RET-07 已在 `core/law/enforcement-registry.toml` 转 `enforced`（R50-W72 在真机运行时门既有 pin 文件 `tests/acceptance/runtime-sihruntime/test_mvp.py` 追加 `RetrievalPins` 13 例，本文件全跑 48 例通过、失败 0；登记册六行挂裁定 `retrieval-enforcement-pins`）。RET-03（账本逐命中回指）与 RET-08（五口同信封总测试）仍如实保留 `pure_law`＋`upgrade_when = "test-appears"`，见裁定 §四。
- [x] RET-07 登记行旧缺口（`webindex` 可重渲未证）已由 R46-W38 行为面补上并由 `RetrievalPins` 钉住（`render_index` 幂等、`verify_index` 干净卷 ok／手改不一致／仓内卷拒）；不再记 broken／deadline W30。
- [x] 搜索工具缺口：R46-W37（本地检索忽略面／检索单元字段）、W38（webindex 渲染与校验）、W39（websearch 归一／去重／排序兜底）行为测试已在树（56 例通过），并已由 `RetrievalPins` 接入真机运行时门 pin。
- 静态项目文档（`README.md`／`docs/ROADMAP.md`／`docs/BACKLOG.md`）仍不在潮汐事务、也不在机械投影覆盖面，随批人工对表（沿用上节记录，非未了项）。
- 生成物与机械投影（`AGENTS.md`／`generated/handbook/HANDBOOK.md`／`generated/view/index.html`）随提交门自动续鲜核对，勿手改。

修订：2026-12-16（R50-W72／RET 执法钉收口；只追加本节，既有正文未改）。
