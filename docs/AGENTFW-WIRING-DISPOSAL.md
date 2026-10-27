# AGENTFW-WIRING-DISPOSAL｜预研件 WIRING_BATCH 差量处置台账

> **差量处置台账·待用户确认。**
> 迁移线末棒盘点稿：把预研件 `agent-framework/WIRING_BATCH.md` 的 29 条差量逐条判三类（A 已覆盖可关闭／B 已被取代／C 真增量待排），只读盘点＋一纸报告，不施工、不立公式、不碰 agent-framework（只读）。
> 盘点日 2026-10-24。前置件：`docs/AGENTFW-COVERAGE.md`（35 条公理级对表，迁移第 0 号证据件——本台账是它的**工程级补充**，两处重叠口径见 §四）。
> 方法：每条按 WIRING_BATCH 原文（含预研件内部已裁定项，照其裁定脉络判）对表本仓法源与执法件，断言带两边文件指针；取证面＝公理册、9 本模型书、rebases、rulings、py/ 执行根与 generated/ 现况，全部实读，无一处凭清单转抄。

---

## 一、总账数字

| 类 | 条数 | 一句话 |
|---|---|---|
| **A 已覆盖可关闭** | 15 / 29 | 本仓已有对应机制（多数更强：公式级＋执法面双在），预研件该条关闭不迁 |
| **B 已被取代** | 11 / 29 | 本仓用不同方案解决了同一问题，预研件条目作废留档 |
| **C 真增量待排** | 3 / 29 | 两边都没有或确有独立价值：D5 意图事件族＋κ 入账、D6 意图流程词、F1 评测合同五元组 |

一句话结论：**29 条里 26 条不用迁**——A/B/C 三组的「已落地」件在本仓全部有对应（覆盖报告 §四「无增量」口径成立，细分见 §四对齐说明）；真正的增量只剩意图层的工程账面（事件族＋κ 入账＋流程词）与评测合同模型，共 3 条，且承接机制（intent-chain、参数件指纹、intake 通道）本仓现成。

---

## 二、逐条三分类（29 条）

图例：**A** 已覆盖可关闭（★＝本仓更强）｜**B** 已被取代｜**C** 真增量待排。指针格式：预研件＝`agent-framework/…`（只读），本仓＝仓内路径。

### A 组 · 宪法正文要求（6 条）

| # | 判 | 两边证据 | 理由 |
|---|---|---|---|
| A1 规范文本落库不落原始串（预研件自裁：分列两格，`expression_text_canonical` 迁移 007） | **A**★ | 预研件：`src/ledger/migrations/007_formula_canonical_text.sql`。本仓：`py/tide_poc.py` `canonical()`（α-归一规范文本，解析器只此一份）＋`derive_identity()` 身份哈希的正是 canon 不是原文＋`py/probe.py` L1 漏斗逐字比 canon；公式面 `core/law/axioms/AX-ALPHA.toml`（`canon(rename(P))=canon(P)`，带 Lean 证书） | 预研件裁定的实质要求「规范文本可查、且指纹哈希的正是它」在本仓**原生成立**，无需分列：身份表 `generated/model/identities.tsv` 即规范身份表，`kernel-check` 门（第 16 道）双面重算逐字节对表。原样投影那格的诉求（保作者原始写法）由模型书正文 `expression` 字段承担——两形态天然分列，不互相顶替 |
| A2 唯一性判据换数学等价类（MOC 三档＋三硬规则） | **A**★ | 预研件：`src/formula/identity.py`＋迁移 009。本仓：`py/tide_poc.py:456` `derive_identity()`——档 A `si:`+sha16(canonical文本｜ctx_version｜上游身份)（规则一绑公理版本、规则二哈希 canon，全中）；解析不了→档 B `human:`+fact_id＋**QUARANTINE 退人隔离区**（:417，未显式签名者不得算已签——规则三禁止自动派生的同构执法）；判重 `IDENT2FACT`＋第二规范形 `FREE2FACT`（换名等价干跑即拦，`py/intake.py` check_draft）。公式面：AX-ALPHA＋`AX-CANON-SUBSET.toml`（`parseable(e) ∨ mark(e, unsupported)`＝「子集外不自动派生」）＋NPL-02 机械判重＋NPL-03 疑似退人（`core/mathematical-model/nameplate-registry.toml`） | 三档架构两边同构，本仓多两层：公式级（两条带 Lean 证书的公理）与真机对表（Rust 核重算全册身份逐字节零差）。预研件 v0.6 修的「人话先到公式后到被丢」缺口本仓不存在（材料断言与公式独立成册、RT-02 双向回指执法） |
| A3 门控引用四元组（semantic_identity＋axiom_context.version＋derivation_chain＋evidence_ref） | **B** | 预研件：`src/ledger/event_types.py` payload 形状＋`src/gate/*` 消费方。本仓：前三元**折进身份哈希本身**——`content_parts()`（`py/tide_poc.py`，canon｜ctx_version｜sorted(upstream_idents)）参与 `si:` 身份派生；第四元独立成族——`core/mathematical-model/evidence.toml` EVI-03（状态只存引用）＋EVI-04（验收吃证据：`passed(c) → ev(refs(gate(c)), gate(c)) = pass`） | 两案取舍：预研件把四元组塞进**门控事件 payload**（引用可携带、可读，但可被伪造者填写）；本仓把前三元**熔进身份指纹**（引用即身份、不可伪造），证据引用独立走 EVI 族。同一问题（门控引用的对象是「哪件事、哪版公理、哪条链、哪份证据」）两边都解了；本仓方案更紧，预研件方案更可读。作废留档 |
| A4 事件类型改名（发规范新名＋读方按族认） | **B** | 预研件：`src/ledger/event_types.py` 族表＋`canonical_event_type()`。本仓：`core/law/cli-registry.toml` 单一事实源＋`py/gates.py` `alignment_problems()` 双向对齐查（门引用的 CLI 注册表无此行、或注册表 in_gates=true 却不被任何门引用，一律红）＋`alignment_selftest()` 负例自证（内存坏料三型篡改必抓） | 同一问题（改名后读方静默漏读＝两份口径的分歧就是漏洞）不同解法：预研件靠「族表＋按族认读」，本仓靠「注册表与门双向对齐＋机械对表门每批实跑」。本仓事件面小（material-events 单一 kind 闭集），无需族表机制。作废留档 |
| A5 canonicalization_level＋grammar_version 进视图 | **A** | 预研件：`FormulaMeta`＋投影层三格。本仓：tier＝`canonical()` 返回档位（alpha_normalized／unsupported）；「哪一版解析器」＝解析器唯一一份纪律（`py/symbols.py` 头注「复用 tide_poc 的 tokenize/Parser，不重写解析器」；`py/intake.py` 同）＋身份绑 `ctx_version`（公理版本参与派生）＋模型书头 `model@<内容哈希>`（版本不写字面量，`core/mathematical-model/evidence.toml` 头注立规）＋`py/kernel_check.py` Rust/Python 双面重算对表；「哪些过期了」＝rebases 申报（§A6）＋GRA-13 陈旧即版本不等 | 三格的实义（规范化档位、解析器版本、记号表版本可查且可判过期）在本仓由「档位进身份派生＋版本＝内容哈希＋重算门」承担，且 canon 口径变更实走过一次全链（RUL canon-type，见 D2）。记号表版本化细则另见 C3 条 |
| A6 废止路径三值＋派生链＋反证引用 | **B**（余量已挂账） | 预研件：lifecycle 四值（v0.7 加 superseded）＋`formula_derivations`＋counter_evidence_ref。本仓：**无多版本并存**——换代走 `core/law/rebases/` 9 件指纹变更申报（如 `canon-type.toml`：fact_id＋old/new 身份＋reason＋ruling，人签）＋RT-05 新鲜（`py/rt_check.py`：claim 的落点公式删了即悬空红）＋GRA-12 判退（reject≡rollback，转移不落账）；派生链＝GRA-01 三族一张图＋GRA-02 血缘出自账本＋`derived_from` 在册校验（intake「推导上游不在册」即拦）；反证＝EVI-01 fail 判值＋EVI-03 只存引用（覆盖报告 V4 同判） | 两案取舍：预研件同一身份多版本并存（active/deprecated/deleted/superseded 四态＋不占位规则）；本仓换版即换指纹、rebase 申报衔接、旧版自然出局——少一套状态机，代价是「同一件事的历史版本」要翻 rebase 链看。**余量如实记**：lifecycle 的公式面（`superseded(x) → x ∉ active_view` 一类）本仓无，已由覆盖报告 §2.4 V3→P4 挂账（评「增量小」，rebases 已承担同职），本台账不重复立候办 |

### B 组 · 施工中暴露的洞（7 条）

| # | 判 | 两边证据 | 理由 |
|---|---|---|---|
| B1 视图防旁路闸残余风险 | **B** | 预研件：投影表与事件路**双读**，逐行校验 event_id 在 events 里存在，防投影被旁路篡改。本仓：**无缓存读路径**——`generated/` 每批由工具重渲＋`py/view.py --check` 重渲与盘上逐字节比对＋手改即门红（视图门/自报门）＋AGENTS.md「generated 勿手改」红线 | 本仓把「视图可信」做成「视图不由人读出、由法源重渲出」——没有可旁路的读路径，闸本身无事可做。代价是每批全量渲（本仓 149 式规模无压力）。预研件的「真实但不相干事件 id 仍能骗过」残余风险随之不存在。作废留档 |
| B2 旧 v0.1 JSONL 账本导入器 | **B** | 预研件：JSONL→SQLite 拆桥后旧账本打不开，需一次性导入器。本仓：**法源即 TOML 模型书**（core/mathematical-model/*.toml），账本 LEDGER 由重放生成（`py/tide_poc.py` 加载全册→注册→派生，`--replay-all` 即通道门）；事件账 `core/law/material-events.ndjson` 仍是 ndjson 原格式在用（`py/transcriber.py` --sign 追加） | 预研件的缺口是自己「拆桥」（换存储格式）造出来的；本仓从未换过载体、法源与账本同源重放，不存在「旧格式打不开」。作废留档 |
| B3 IntegrityError 分流（撞车 vs 悬空） | **A** | 预研件：`src/formula/registry.py` 异常分流待做。本仓：`py/intake.py` check_draft 天生分流——撞车类：「身份撞车：与 X 同身份」「自由变量换名等价：与 Y 同形」；悬空类：「公理指针不存在：AX-…」「推导上游不在册：…」，各报各的错、互不归并 | 错误分类学（名字撞车≠悬空引用）两边同判；本仓在入库通道单点执法，无需异常分流改造 |
| B4 S5→S7 门控适配器（level/tier 接线） | **B** | 预研件：S5 门控用 decision+level、S7 编排层用 decision+tier，两者未接线。本仓：无此分层——门即 20 道 CLI 门（`py/gates.py` GATES 表），编排即 gates 总门一条命令跑完；门与命令的对表由 cli-registry 双向对齐查执法（同 A4 证据） | S5/S7 是预研件内部分层债（门控设备与编排层各自演化出两套字段），本仓门面单一、无适配器需求。「门控判定与执行编排对表」这一本义由注册表双向对齐＋总门任一红即红承担。作废留档 |
| B5 informal_gloss 去处＋公式→严格文档输出面 | **A**★ | 预研件：三存储格＋派生量 gloss_status＋`recipes/formula_document.yaml` 模板＋`ui/renderer.py` 扩展。本仓：**公理级**——`core/law/axioms/AX-GLOSS.toml`（`hash(pair(Phi, G)) = hash(Phi)`，人话不进指纹）；陈旧＝派生量——GRA-13 版本不等即陈旧＋THM-03（`stale.value = derived(gloss, version)`，`core/mathematical-model/tide-transaction.toml`，不落库实时算）；严格文档面＝`py/view.py`（判据住 `core/law/view-template.toml`、槽位 kind 闭集加载即验、缺格标「—」不拿默认值冒充、每批 --check 逐字节对表） | 覆盖报告 §2.7 D4/D5 同判（本仓更强：预研件 A19/A20 是工程验收，本仓是公理＋定理）。「呈现不编造」两面同律：预研件缺格标 TODO、本仓缺格标「—」 |
| B6 符号表 definition_id 留空 | **A** | 预研件：数学层符号表 definition_id 留空、靠补最小定义兜外键。本仓：`py/symbols.py` 符号门四查——扫全部模型书抽符号算**派生面**，与声明面 `core/law/signature.toml` 对表；每符号记 `defined_in`（左侧出现位，如 signature.toml:1039 `defined_in = "THM-04"`）；缺声明面 fail-closed 不跳过；表里有公式没用＝黄（孤儿不红但报） | 「符号引用与定义表真正接起来」正是 symbols 门的职分，且双向（用了没报＝红、报了没用＝黄）。派生面落 `generated/model/symbols.tsv` 随批重渲 |
| B7 证据库三列只建不填（semantic_identity／derivation_id／producer_agent_id） | **A** | 预研件：三列已建、来源待补。本仓：三列实义各有公式级载体——身份锚定＝witness 夹具 `fact` 字段逐条锚公式（`py/witness/*.toml`）＋EVI-03 引用面；派生来源＝EVI-04 `derived_from = ["ONT-23","EVI-01"]`＋ANC-08 证据分型闭集（proof/check/trace/stat 四值）＋ANC-09 证据件必带种类（无种类即不合形）＋ANC-10 不可信通道收口（`core/mathematical-model/anchor-algebra.toml`）；生产者＝EVI-02 `producer(e) ≠ owner(claim) ∧ ≠ executor(claim)` | 预研件是「列建了等数据」，本仓把同一批诉求长成了公式（ANC-08..10 系锚点立法批二入册）＋夹具＋门（见证门/覆盖门）。列本身是 SQLite 实现细节，不迁 |

### C 组 · MOC 已拍板三件（3 条）

| # | 判 | 两边证据 | 理由 |
|---|---|---|---|
| C1 外部库只做交叉验证不做源（适配器＋external_ref＋library_version＋adapter_version） | **A**（概念级） | 预研件：裁定已落地（庚队），`src/external/crosscheck.py`（stub 样本）。本仓：同构原则已立法——`core/law/eye-policy.toml` 角色二分：ranker（定排者）恰一只且**必须确定性、加载即拒非确定者**；nominators（提名者，含 eye-llm-judge／eye-c7tower）0..N、**只提名不定案**、缺席不瘫 | 「外部只做验证不做源」的本义＝外部输出永远不是权威，本仓以「外部眼只提名、定排者必确定」执法同一条纪律。外部**数学库**适配器面本仓暂无消费者（预研件自己也只是 stub 样本）；若将来引入，按铭牌规矩（`core/law/device-plates.toml`）逐件立牌即可，无独立候办价值 |
| C2 门控收缩三道（G1 格式／G2 语义身份／G6 退人；G4/G5 暂缓） | **B** | 预研件：三道门＋暂缓闸。本仓：20 道 CLI 门全 fail-closed（`py/gates.py`，任一红即红）＋「G1 格式」＝intake 表达式解析不了不许入册＋symbols 门形状四查＋「G2 语义身份」＝NPL-02 判重＋intake 身份撞车/换名等价即拦＋「G6 退人」＝QUARANTINE 隔离区＋NPL-03 疑似退人；G4/G5 的本义＝hookgate 提交门（GRA-14 无已签核包不许提交）＋signoff 人签面 | 三道门是预研件**门控实现架构**（把判据分组挂进门控设备），本仓用「20 道独立门＋法源侧判据数据件＋总门合取」承担同一本义——机械拒与退人分档两边同在。Γ 五 γ 合取公式化／场景判据隔离的残余已由覆盖报告 §2.5 G2/G3→P3 挂账（建议弱化为 law 数据件或裁定不迁），本台账不重复立。作废留档 |
| C3 canonicalize 输出 Unicode＋映射表/别名表版本化 | **A**（概念级） | 预研件：裁定三件（映射表独立版本化对象、歧义边界声明、别名表）。本仓：规范文本输出 Unicode 运算符——全册公式正文即 ∧∨→⟺⊆∈ 全 Unicode（9 本模型书通例，`canonical()` 归一）；「映射表版本化」＝**版本不写字面量、指纹＝全文哈希机器派生**之规（eye-policy/signoff-policy/device-plates 同规，政策件头注）——映射表若单独立件，同规即得版本化；「改映射＝触发重算」＝换 canon 口径→全册身份变→rebases 申报＋签核包重签＋GRA-13 下游陈旧，**实走过一次**（`core/law/rebases/canon-type.toml`：normalize 改用 out(i)，canon 作用于值）＋kernel-check 双面重算把关 | 三件裁定的实义（Unicode 为权威、口径变更有版本可查、变更触发重算）本仓均有执法面；`·`/`÷` 歧义边界与别名表细则是预研件解析器实现细节，本仓解析器口径不同（Unicode 直书），不迁 |

### D 组 · 整条缺失（6 条）

| # | 判 | 两边证据 | 理由 |
|---|---|---|---|
| D1 解析器升级的潮汐重算 | **A**★ | 预研件：**自身未实现**（acceptance A14 标未验，差量在册）。本仓：`core/mathematical-model/tide-transaction.toml` TID-01/05/06/14（Affect＝闭包／闭合三条件／全成或全退）＋THM-01/02/03＋`py/tide_poc.py` TIDES 实装（息入账/消回执/闭合判定）＋`py/ironbird/pcm.py` 事件照潮汐入账＋`py/tide_poc.py` 自检门（第 1 道） | 覆盖报告 §2.10 T1 同判「本仓远强：法源＋执法＋Rust 真机三面齐，预研件这条自己没做出来」。升级重算路径＝rebases＋GRA-13＋THM-02/03（见 A5/A6/D2 各条）。关闭 |
| D2 notation_only 版本演进路径 | **A** | 预研件：同语义身份只改写法应产新版本，整条路径缺。本仓：记号/口径变更→**指纹变**→`core/law/rebases/` 申报（old/new 身份＋reason＋ruling，人签）→签核包重签→RT-05 保证旧落点悬空即红；「同写法不改身份」由 AX-ALPHA 执法（canon 相同＝身份相同，改的只是空格/记号别名不成新事实） | 本仓不取「同身份多版本并存」路（同 A6 取舍）：换版＝换指纹＋rebase 衔接，同职已履。canon-type rebase 即实走样例。覆盖报告 §四「D2 记号演进＝铭牌/指纹已有」同判。关闭 |
| D3 门控重人后的回写闭环 | **A** | 预研件：退人→人改→再登记回环缺。本仓：闭环每段有机械面——拦：intake 退人档/撞车即拦＋QUARANTINE 隔离；人改：草稿件待人签（intake 干跑不改盘）；再登记：intake --write 过闸自动产**签核包**（六件套：变更清单/波及闭包/查重比对/人话 lint/RT 四检/近邻节）；人签：`py/signoff.py sign/reject`（驳包也落台账、一包一决）；收口：hookgate 提交门（GRA-14 没有已签核包不许提交） | 覆盖报告 §四「D3 重人回写＝签核包流已有」同判。「机器不拍板、要人裁」的机器可读标记（requires_human/disposition）对应本仓 QUARANTINE 状态＋签核台账。关闭 |
| D4 组件确定性类型标记（pure／anchored） | **A**★ | 预研件：**自身未验**（组件上无标记字段，acceptance 标「未验」）。本仓：**公式级**——THM-04 纯性传播 `pure(C) ⟺ ∀ d . d ∈ devices(C) → pure(d)`（`core/mathematical-model/tide-transaction.toml:206`，derived_from ONT-08）＋执法面：eye-policy ranker 必须确定性（加载即拒非确定者）＋提名者（anchored 同义）输出录音可回放（`generated/model/eye-recordings/`）＋probe 自检「铭牌稳定」 | 覆盖报告 §2.9 C2 同判「本仓更强：预研件 D4 连标记字段都没有，本仓有公式＋见证＋铭牌＋录音四件套」。anchor=(model,prompt_hash,snapshot) ≈ 眼窝铭牌哈希＋响应哈希。关闭 |
| D5 意图层接口面＋B8 κ/迁移变更入账 | **C**（P2） | 预研件：`intent.*` 事件族零载体、κ 无入账落点（acceptance A15b/c 标已知差量）。本仓：**公式面已超前**——intent.toml INT-01..22（含二批 59094a1 新入 INT-18..22：包线收纳/判同含双向收纳/塌缩闸/假设承诺域 `hyp.kappa∈[0,1]`/假设回退随己闸——**假设账本形已在公式层**）；可执行件 `py/intent_chain.py` v0（INT-09..12 逐式实现，第 20 道门）；**缺的是账面**：无 intent.* 事件族、κ 变更无入账落点、intent-chain 中间量走 stderr 不入账 | 这是 29 条里最大的一条真增量。覆盖报告 I3/I4 同判（P2），其 I5 主体（判同收纳/IntentHypothesis）已被意图册二批部分兑现——**快照已过时一角**，见 §四。去向：intent-chain v1 批（intent-dock-1 裁定线），承接机制现成——κ 值声明进 `core/law/intent-chain-params.toml` 指纹（改值即换指纹走修订链）＋迁移事件走 material-events 通道 |
| D6 「意图确认／意图迁移」流程词入册 | **C**（P3·低） | 预研件：查过 sia-harness 词册无此二词（跨仓动作）。本仓：`core/law/terms.toml` 有 intent（BDI 锚）、commitment-strength、backtrack、query-policy，**无「意图确认」「意图迁移」两枚流程词**；词册门（第 7 道 `py/terms.py`）执法「断言用词在册」 | 预研件说的是 sia-harness/nomenclator（跨仓），本仓处置应落**本仓 terms.toml**（词册门禁自己执法）——落点变了、诉求仍在：D5 的事件族一旦立名，流程词须同批在册，否则材料断言用词进不了词册门。单独入册无价值，随 D5 顺带 |

### E 组 · v0.1 已知边界（6 条）

| # | 判 | 两边证据 | 理由 |
|---|---|---|---|
| E1 哈希链验不出尾部截断（预研件已用水位印关闭） | **B**（余量如实记） | 预研件：sqlite_sequence 水位印（删尾巴→重开即报错）。本仓：材料事件账 `core/law/material-events.ndjson` 是**法源侧 git 在册件**——篡改/截断由 git 历史＋pre-commit 提交门兜住（py/hooks＋GRA-14）＋`py/transcriber.py --check` 事件链自洽（prev/hash 逐条、kind 闭集、签名人非空）；LEDGER 哈希链由 `py/tide_poc.py` verify_chain＋自检门每批验 | 同一问题（尾部截断的可见性）不同解法：预研件水位印（存储引擎内建），本仓 git＋门禁（法源件入版本控制）。**如实注**：单看文件内链，前缀一致的尾部截断两边都验不出——本仓靠 git 承担这层；当前事件账仅 2 行、规模极小，若未来事件账大到 git 兜不住，再候办水位印（届时升 C，现不立） |
| E2 首红阶段默认开（DEFAULT_FIRST_RED） | **B** | 预研件：宽容期开关待 MOC 定。本仓：无宽容期概念——20 道门全 fail-closed 常开、每批实跑；AGENTS.md 红线「每笔提交门禁全绿」「缺件即红，不跳过不默认」 | 本仓立场即「不设首红」：门禁不分新旧、红就是红。预研件的待拍板项在本仓由制度先 answer 了。作废留档 |
| E3 组件表不入账本（与「一切可追溯」有张力） | **A** | 本仓：ONT-22 执行必入账＋AGT-03 每步必入账＋`py/ironbird/pcm.py` 每台调用一条 dev.record；组件构成面＝ONT-10/ONT-03 在册＋`py/ironbird/plans.toml` 装配声明（法源锚）＋铭牌册 device-plates（含 watch 值守面，无人盯即红） | 张力已解：本仓组件表住法源侧（plans＋铭牌，git 在册、有值守执法），执行流水住账本——两面都在追溯面内。覆盖报告 §2.9 C1 同判 |
| E4 证据 HMAC 需同一把密钥 | **B** | 预研件：不注入则全量不可采信（部署负担）。本仓：证据**可机械重算**——witness 有限赋值逐项查解释表（缺项即红、绝不默认真）＋Lean 证书门（certificates 有证必绿、只进 CI）＋kernel-check 双面重算逐字节对表＋ANC-08/09 证据分型必带种类 | 同一问题（证据真伪）不同解法：预研件靠 HMAC 信任链（密钥分发负担），本仓靠重算（判卷路径零 LLM、证据非信任品而是验证品）。部署无密钥注入负担。作废留档 |
| E5 PDF 中文降级为 `?` | **B** | 预研件：UI 渲染 PDF 字形问题待修。本仓：输出面＝**HTML 单文件 UTF-8**（`py/view.py`：`<meta charset=utf-8>`、html.escape 转义、人双击就能看），无 PDF 生成路径 | 本仓呈现面无此问题；预研件 PDF 修法（换字体库）对本期迁移无参考价值。作废留档 |
| E6 block 档要求 target_ref 已在账本存在 | **A** | 预研件：接线批随 A3 一并处理（待做）。本仓：四面执法——RT-04 回指可解（`py/rt_check.py`：索引每个 ←M-xxx 必须在 claims 对上号，指空即红）＋RT-05 新鲜（落点公式不在册即悬空红）＋intake「公理指针不存在/推导上游不在册」＋gates 双向对齐（门引用的 CLI 注册表无此行即红） | 「门控引用的对象必须真实存在」这一纪律在本仓每个引用面（断言回指、推导上游、门-注册表）都有机械检查、负例夹具证闸可杀。A3 本体判 B（见上），此边界条独立成立 |

### F 组 · 数学模型入库（1 条）

| # | 判 | 两边证据 | 理由 |
|---|---|---|---|
| F1 评测配置五元组（Target/Dataset/Exec/Judgment/Evidence：三条判据公式＋合同配方＋判定求值器，46＋31 条机械验） | **C**（P5） | 预研件：已入库（`corpus/eval/EVAL-*.yaml`＋`recipes/eval_contract.yaml`＋`recipes/judgment_evaluator.yaml`＋`src/checks/eval_contract.py`＋`src/judgment/evaluator.py`）。本仓：**概念级对应物在、形式模型无**——witness（判值设备＋夹具，`py/witness.py`）＋pcm（标准任务集量「法源预测 vs 铁鸟实测」偏差，`py/ironbird/pcm.py`）＋kernel-vectors（对照向量）三件各承一角，但「评测合同」作为形式模型（五元组形状进公式、来源约束进谓词、层域唯一三面对表）无对应 | 覆盖报告 R5 同判（其 §五序 P5）。**独立价值确凿**：预研件自带判据公式三条＋两台设备＋77 条机械验＋正负夹具，迁移材料现成；「来源约束必须进谓词」与「层域唯一三面相等」两条纪律对本仓将来立评测面有直接借鉴。**诚实评级中偏低**：本仓当前评测需要（pcm 标准任务集）已覆盖批级需要，无立即消费者——候办不排前。去向：判据公式走 intake 通道入册；合同形状进 law 数据件；两设备对照 witness/pcm 面（不照搬代码，按铭牌规矩立本仓设备） |

---

## 三、C 类候办清单（3 条，按优先级）

| 序 | 项 | 优先级 | 去向建议 | 一句话理由 |
|---|---|---|---|---|
| 1 | **D5 意图事件族＋B8 κ/迁移变更入账** | **P2**（高——3 条里唯一「高」，也是全表唯一值得排前的） | intent-chain v1 批（`core/law/rulings/intent-dock-1.md` 裁定线）：intent.* 事件族（意图确认/变更）＋κ 值声明进 `core/law/intent-chain-params.toml` 指纹（改值即换指纹走修订链）＋迁移事件走 material-events 通道 | 意图层是本仓当前活跃线（intent-dock-1、意图册二批连续推进），公式面 INT-01..22 已就绪、假设账本形已在公式层，**独缺账面**——增量小而承接面全部现成，性价比最高 |
| 2 | **F1 评测合同五元组** | **P5**（中偏低） | 独立小批可先行：三条判据公式（EVAL-AN/LY/JG）经 `py/intake.py` 通道入册（或新册「评测合同」）；合同形状立 law 数据件；两设备按铭牌规矩立本仓设备、对照 witness/pcm 面 | 迁移材料现成（77 条机械验＋夹具）、设计成熟；但本仓当前无立即消费者（pcm 已覆盖批级评测需要）——宁低勿高，排 P5 与覆盖报告 §五对齐 |
| 3 | **D6 意图流程词两枚** | **P3·低**（随 D5 顺带，单独不做） | D5 落地同批：`core/law/terms.toml` 加「意图确认」「意图迁移」两枚流程词（公开锚：KAOS 意图确认／意图迁移为需求工程标准术语，预研件 D6 已核锚） | 词是给 D5 的事件族起名用的——名字先于事件族入册没有消费者；事件族立名时同批入册，词册门（第 7 道）自会执法「断言用词在册」 |

**不迁清单（26 条，作废留档）**：A1/A2/A5/B3/B5/B6/B7/C1/C3/D1/D2/D3/D4/E3/E6 关闭（本仓已有对应，多数更强）；A3/A4/A6/B1/B2/B4/C2/E1/E2/E4/E5 作废（本仓异案同解，两案取舍已录 §二）。

---

## 四、与覆盖报告（AGENTFW-COVERAGE.md）的口径对齐

两份报告重叠面＝覆盖报告 §四「增量资产盘点」的 WIRING_BATCH 行（「D1 潮汐＝本仓已有（可闭）；D2 记号演进＝铭牌/指纹已有；D3 重人回写＝签核包流已有；D4＝THM-04 已有；D5/D6 意图层接口面与词册→intent-chain v1 批；A/B/C 组已落地件两边均有对应，无增量」）。对表结果：

1. **D1/D2/D3/D4 四条两处同判**（已覆盖），指针一致。✅
2. **D5/D6 两处同判**（真增量→intent-chain v1 批）。✅ 本台账补充：D5 的公式面部分已被意图册二批（commit 59094a1，INT-18..22）兑现——覆盖报告写作时该批未落，其 I5「❌ 未覆盖」快照**已过时一角**（判同收纳与假设账本形已入册，剩 ≡/⊑ 之外的账本层与事件面）。这不构成两报告矛盾，是覆盖报告待确认稿的正常时效差，定稿时按本台账现况修。
3. **「A/B/C 组已落地件两边均有对应，无增量」——结论成立，口径需细分**：本台账把「有对应」细分为 A（同机制覆盖，15 条中占 A/B/C 组的 12 条）与 B（异案同解，A3/A4/A6/B1/B2/B4/C2）。细分不改「无增量」结论，但 A6 与 B4 严格说是「本仓用不同架构解了同一问题」，归「有对应」略宽——本台账按 B 记，理由与取舍已录 §二。
4. **一处覆盖报告自身的不一致，本台账的判断**：其 §2.4 V3 把 lifecycle 面判「❌ 未覆盖（P4 建议低：可在 tide 册补 `superseded(x) → x ∉ active_view`）」，而 §四概括句说 A 组无增量——A6 正是 lifecycle 面，两处自相张力。**本台账的判断**：A6 判 **B（已被取代）**——工程目的（旧版退出视图/换代衔接）由 rebases＋RT-05＋GRA-12 履行，V3 的公式化建议视为数学完备性可选项、维持 P4 挂账不动。即「工程面无增量」（§四口径）与「公式面可选补一条」（V3 口径）两个层次各自成立，不冲突；本台账不因 A6 新增候办。
5. **覆盖报告未展开的 E 组与 F 组**，本台账补齐：E 组 6 条判 3A＋3B（无候办；E1 尾部截断的「水位印」留了一句升级条件——事件账规模大到 git 兜不住时再议，届时升 C）；F1 与覆盖报告 R5/P5 完全对齐。

---

## 五、读不透与未核实清单（如实）

- 预研件 `WIRING_BATCH.md` 所引 `WIRING_BATCH_PLAN_V0*.md` 与 `CORPUS_MIGRATION_V06.md` 开工单**未逐件开箱**——各条的落地实况以 WIRING_BATCH.md 自述（含各版完工报告）为准，本台账未复核预研件源码级落地质量（只读盘点，不迁移，无此需要）。
- F1 判据公式的可译性未机械核（三条 EVAL 公式未跑 `py/probe.py` 撞近邻）——候办启动时按 intake 通道规矩现跑，本阶段不预判撞墙。
- 本仓 `rust/` 真机内核与 `runtime/`（他窗在制）仍只依法源件与门清单记录，未下到源码级——与覆盖报告 §七同口径。

（完）
