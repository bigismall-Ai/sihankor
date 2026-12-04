# 司衡仓 AGENTS（代理须知）

> 生成物·勿手改·python3 py/guide.py --agents 重渲（RUL cli-registry；叙述与版面住 core/law/agents-template.toml——改叙述走模板随裁定，数字渲染时机械抽取）。

## 这是什么仓

一句话：公式是唯一说了算的东西；代码只是执法；人话只是解释；一切实测对不上的法，按制度回炉。本仓（sihankor）＝数学模型驱动范式的法源与执法面：判据（公理册、模型书、词册、铭牌、政策、模板、裁定）住 core/law/ 与 core/mathematical-model/，执法工具住 py/，真机内核住 rust/，生成物住 generated/（勿手改）。工作方式＝工具出题、人（或代理）填表、工具机械收表；一切门禁 fail-closed：缺件即红，不跳过不默认。

## 两根结构（法源根 core/ 与执行根 py/·rust/）

两根：core/ 是法源根——判据住数据件（law/ 下公理册 axioms/、裁定 rulings/、词册、符号表、铭牌、政策、模板、注册表；mathematical-model/ 下模型书与材料册），改判据走法源（随裁定、随签核），不走改码；py/ 与 rust/ 是执行根——代码只求值、零私设规则，Python 面与 Rust 面对表一致（铁鸟对真机）。两根之间零走私：执法不自立判据、法源不含代码。generated/ 是生成物面——由工具随批重渲（视图、账本、报告、身份表），手改即门红。

地图（机械扫，今日盘况）：
<<<<<<< HEAD
- 仓根：core／docs／experiments／generated／lean／ledger／models／philosophy-feedback／py／runtime／rust（另 BACKLOG.md、DONE-B61.txt、DONE-B75.txt、DONE-B78.txt、DONE-B80.txt、DONE-B81.txt、DONE-B82.txt、DONE-B83.txt、DONE-B84.txt、DONE-B86.txt、README.md、REPORT-b1-nameplate.md、REPORT-c-ledger.md、REPORT-c1-certlink.md、REPORT-cov1.md、REPORT-cov2.md、REPORT-cov3.md、REPORT-cov4.md、REPORT-d1-direction.md、REPORT-f1-guard.md、REPORT-f2-lawgate.md、REPORT-f3-backfill.md、REPORT-h1-subtype.md、REPORT-h3-signfix.md、REPORT-h5-signfix2.md、REPORT-i1-turn.md、REPORT-i2b-evidence.md、REPORT-j1-leanbug.md、REPORT-k1-drift.md、REPORT-l1-minigen.md、REPORT-l2-fullgen.md、REPORT-m1-ledger-sig.md、REPORT-n1-agentrt.md、REPORT-n2-ctx-npl.md、REPORT-p0-lean-tier.md、REPORT-p05-signoff-scope.md、REPORT-p06-evidence-debt.md、REPORT-p07-sign-mandate.md、REPORT-p1a-proof-ledger.md、REPORT-p1b-derive-check.md、REPORT-p1c-witness-neg.md、REPORT-p2-type-names.md、REPORT-p3-mathlib-pkg.md、REPORT-p4-first-proof.md、REPORT-p4b-conv07.md、REPORT-p5a-heavy-types.md、REPORT-p5b-split-names.md、REPORT-p5c-global-model.md、REPORT-p5d1-book-models.md、REPORT-p5d2-book-models.md、REPORT-p5e-split-2.md、REPORT-p6a-mathlib-ci.md、REPORT-p6b-four-numbers.md、REPORT-r1-zeropred.md、REPORT-r2-agentrt.md、REPORT-r3-tide.md、REPORT-s1-propsort.md、REPORT-s2-splitlow.md、REPORT-s3-splitmid.md、REPORT-s4-exprgap.md、REPORT-t1-signoff.md、REPORT-t2-cert.md、REPORT-t3-cache.md、REPORT-t4-symbolmap.md、REPORT-t5-types.md、REPORT-t6-proptests.md、REPORT-t7-proofs.md、REPORT-t8-compress.md、REPORT-t9-boundary.md、ROADMAP.md、SPEC-generic-types.md、lean-toolchain、siinfer-disk-migration.sh、web-6ae1a7391.ndjson、web-6ae1a82c.ndjson、web-main.ndjson、web-main.pre-3pane-demo.ndjson、web-projects.json、web-projects.pre-3pane-demo.json、我的会话.ndjson）
=======
- 仓根：core／docs／experiments／generated／lean／ledger／models／philosophy-feedback／py／runtime／rust（另 BACKLOG.md、DONE-B61.txt、DONE-B75.txt、DONE-B78.txt、DONE-B80.txt、DONE-B81.txt、DONE-B82.txt、DONE-B83.txt、DONE-B84.txt、DONE-B86.txt、README.md、REPORT-b1-nameplate.md、REPORT-c-roundtrip.md、REPORT-c1-certlink.md、REPORT-cov1.md、REPORT-cov2.md、REPORT-cov3.md、REPORT-cov4.md、REPORT-d1-direction.md、REPORT-f1-guard.md、REPORT-f2-lawgate.md、REPORT-f3-backfill.md、REPORT-h1-subtype.md、REPORT-h3-signfix.md、REPORT-h5-signfix2.md、REPORT-i1-turn.md、REPORT-i2b-evidence.md、REPORT-j1-leanbug.md、REPORT-k1-drift.md、REPORT-l1-minigen.md、REPORT-l2-fullgen.md、REPORT-m1-ledger-sig.md、REPORT-n1-agentrt.md、REPORT-n2-ctx-npl.md、REPORT-p0-lean-tier.md、REPORT-p05-signoff-scope.md、REPORT-p06-evidence-debt.md、REPORT-p07-sign-mandate.md、REPORT-p1a-proof-ledger.md、REPORT-p1b-derive-check.md、REPORT-p1c-witness-neg.md、REPORT-p2-type-names.md、REPORT-p3-mathlib-pkg.md、REPORT-p4-first-proof.md、REPORT-p4b-conv07.md、REPORT-p5a-heavy-types.md、REPORT-p5b-split-names.md、REPORT-p5c-global-model.md、REPORT-p5d1-book-models.md、REPORT-p5d2-book-models.md、REPORT-p5e-split-2.md、REPORT-p6a-mathlib-ci.md、REPORT-p6b-four-numbers.md、REPORT-r1-zeropred.md、REPORT-r2-agentrt.md、REPORT-r3-tide.md、REPORT-s1-propsort.md、REPORT-s2-splitlow.md、REPORT-s3-splitmid.md、REPORT-s4-exprgap.md、REPORT-t1-signoff.md、REPORT-t2-cert.md、REPORT-t3-cache.md、REPORT-t4-symbolmap.md、REPORT-t5-types.md、REPORT-t6-proptests.md、REPORT-t7-proofs.md、REPORT-t8-compress.md、REPORT-t9-boundary.md、ROADMAP.md、SPEC-generic-types.md、lean-toolchain、siinfer-disk-migration.sh、web-6ae1a7391.ndjson、web-6ae1a82c.ndjson、web-main.ndjson、web-main.pre-3pane-demo.ndjson、web-projects.json、web-projects.pre-3pane-demo.json、我的会话.ndjson）
>>>>>>> law/theorem-c-roundtrip
- core/law/：agents-template.toml、approval-auth-policy.toml、assets.toml、budget-policy.toml、chat-memory.toml、cli-registry.toml、code-probe-policy.toml、concurrency-policy.toml、context-kind-groups.toml、context-kinds.toml、coverage.toml、decision-policy.toml、device-plates.toml、direction-law.toml、enforcement-registry.toml、evolution-charter.toml、evolution-policy.toml、expr-gap.toml、eye-policy.toml、feedback-policy.toml、gate-faces.toml、gate-wiring.toml、goals.toml、guard-actions.toml、guard-cases.toml、guard-policy.toml、guard-secrets.toml、header-claims.toml、health-policy.toml、intent-chain-params.toml、intent-pipeline-law.toml、judge-adapters.toml、judge-supply-chain.toml、layer-boundary-loading.toml、lease-policy.toml、ledger-policy.toml、lesion-policy.toml、liveness-policy.toml、memory-policy.toml、merge-review-policy.toml、model-assets.toml、model-coverage.toml、mutation-policy.toml、orchestration-policy.toml、plate-policy.toml、redblue-tool.toml、roundtable-policy.toml、seat-policy.toml、semantic-gate.toml、severe-testing.toml、shell-isolation-policy.toml、signature.toml、signoff-policy.toml、sorts.toml、symbol-map.toml、taskbook-policy.toml、terms.toml、undeclared-symbols.toml、view-template.toml、work-dedupe-policy.toml、work-terms.toml、workorder-policy.toml＋子目录 axioms、directions、mutations、plates、rebases、rulings；core/mathematical-model/：15 本模型书＋_material/
- py/：73 件（含统一入口 sih 与共享加载器）；py/ironbird/：5 件（设备/网关/夹具在内）
- rust/：sihankor-core（真机内核）
- generated/：assay-support／evolution／ironbird／lean／model／redblue／selftest／taskbook／view（生成物勿手改，随批重渲）

## 五条红线（只给指针，不抄原文）

- **判据住法源侧数据件，代码只求值** → core/law/（模板 view-template.toml、政策 signoff-policy.toml、注册表 cli-registry.toml、铭牌 device-plates.toml）；RUL view-template、signoff-d0、cli-registry
- **零指纹漂移——公式、公理、生成物事实面不手改** → generated/model/identities.tsv 与 generated/ 全目录（随渲重产）；RUL structure-and-rt、rust-core-v1
- **每笔提交门禁全绿（GRA-14：没有已签核包不许提交）** → py/hooks/pre-commit（快速面）与 py/gates.py（全量面）；RUL first-flight
- **每法有消费者、每检查有反例（闸可杀，不自证）** → 各门自带负例夹具（py/rt_check.py、py/view.py、py/gates.py 对齐查自测）；RUL structure-and-rt、iron-bird-env
- **人签立法与政策、机器签实例、证明只进 CI；散文不承重但留痕** → core/law/rulings/（裁定正文只由设备渲，RUL ruling-normalizer）与 core/law/axioms/*.lean（证明，RUL lean-auto）

## 今日现数（机械抽取，勿抄进别处）

- 公式身份：262 条（generated/model/identities.tsv）
- 材料断言：269 条（core/mathematical-model/_material/claims.toml）
- 裁定：87 件（core/law/rulings/）
- 铭牌：18 张——被组件引用＋值守面之外无人盯即红；声明值守 11 张（gate 10／gateway 1）、封存 0（core/law/device-plates.toml）
- 门：33 道（py/gates.py GATES 现数）
- CLI：66 件仓内（被门引 33 件）＋3 行 runtime 指针（core/law/cli-registry.toml）

## 命令面（CLI 注册表现况）

统一入口：python3 py/sih.py <名> [参数…]（薄壳，参数原样转发；无参即列全部命令）

门（33 道，按跑序——门与注册表双向对齐，gates 自检执法）：
1. 自检 ← tide-poc（py/tide_poc.py）
2. 裁定 ← ruling（py/ruling.py）
3. 证书 ← certificates（py/certificates.py）
4. 见证 ← witness（py/witness.py）
5. 推导 ← derive-check（py/derive_check.py）
6. 覆盖 ← coverage（py/coverage.py）
7. 合拢 ← rt-check（py/rt_check.py）
8. 词册 ← terms（py/terms.py）
9. 符号 ← symbols（py/symbols.py）
10. 核签 ← signoff（py/signoff.py）
11. 誊写 ← transcriber（py/transcriber.py）
12. Lean ← lean-sketch（py/lean_sketch.py）
13. 通道 ← intake（py/intake.py）
14. 视图 ← view（py/view.py）
15. 铁鸟 ← pcm（py/ironbird/pcm.py）
16. 真机对表 ← crosscheck（py/ironbird/crosscheck.py）
17. 内核对表 ← kernel-check（py/kernel_check.py）
18. 提交门 ← hookgate（py/hookgate.py）
19. 自报 ← guide（py/guide.py）
20. 装配 ← context-assembler（py/context_assembler.py）
21. 意图链 ← intent-chain（py/intent_chain.py）
22. 聊天口 ← chat-entry（py/chat_entry.py）
23. 严酷 ← severity（py/severity.py）
24. 防漂 ← header-claims（py/header_claims.py）
25. 台账 ← page-ledger（py/page_ledger/cli.py）
26. 执法登记 ← enforcement-registry（py/enforcement_registry.py）
27. 模型覆盖 ← model-coverage（py/model_coverage.py）
28. 真机运行时 ← runtime-tests（py/runtime_tests.py）
29. 接门 ← gate-wiring（py/gate_wiring.py）
30. 类型层负例 ← type-negatives（py/type_negatives.py）
31. 法源覆盖 ← lawcov（py/lawcov.py）
32. 方向受理 ← direction（py/direction.py）
33. 语句链接 ← formula-link（py/formula_link.py）

命令（66 件仓内＋3 行指针）：
- tide-poc（门） 潮汐事务 PoC —— 法源件→注册→潮汐（息/消/闭合）→派生视图，走一遍是否可行。
- ruling（门） 裁定归一化设备（ruling）——裁定正文只由设备渲，不手写迁入。
- certificates（门） 证书门禁（certificates）——核「有证必绿」，只进 CI，不进运行时。
- witness（门） 组件构成见证设备（witness）——拿有限赋值把公式算一遍，跟夹具的期望对表。
- derive-check（门） 推导边反例搜索（derive-check）——拿见证夹具的有限模型搜「父真∧子假」，另核同书能否同时满足。
- coverage（门） 覆盖门禁（coverage）——双向覆盖＋设备面执法：公式有材料锚、有见证；铭牌有考卷。缺一即红。
- rt-check（门） 合拢门禁（rt_check）——回溯闭合的执法面：对已发布的索引面跑四检。
- terms（门） 词册门禁（terms）——自建词册第一版：查词条本身，再核材料断言用词在册。
- symbols（门） 符号表门禁（symbols）——扫公式抽符号、算派生面、与声明面对表。
- signoff（门） 核签（signoff）——按政策件给模型书变更集定档、备签、自动签与台账红线。
- transcriber（门） 誊写员（transcriber）v1——口述文本机械誊成材料断言草稿，人点头落册，人签转正。
- lean-sketch（门） Lean 骨架（lean_sketch）——把模型书自动译成 Lean 4 骨架并跑类型检查。
- type-negatives（门） 类型层负例（type-negatives）——「该拒的都拒」真跑探针；任一该红不红即红。
- intake（门） 入库通道（intake）——把一条新公式从草稿送到「能不能入册」的判定。
- view（门） 总览视图（view）——照法源侧模板把模型渲成一张单文件 HTML，人双击就能看。
- pcm（门） 铁鸟 PCM（产品校准监控 PoC）——每批跑标准任务集，量测「法源预测 vs 铁鸟实测」的偏差。
- crosscheck（门） 真机对表（crosscheck）——Rust 核心 v0 过铁鸟同一套验收单的执法面（第十五道门）。
- kernel-check（门） 内核对表（kernel_check）——判卷机核心 v1 过验收单的执法面（第十七道门）。
- lawcov（门） 法源覆盖（lawcov）——凡改过法源面的提交，其公式身份／符号变更必须有已签事件覆盖。
- direction（门） 方向受理（direction）——人一句话不是公理：原文留存→拆条款→五闸→冻结→人签。
- hookgate（门） 提交门（第十六道）：GRA-14 执法面的在位检查。
- context-assembler（门） 上下文装配器（context-assembler）——按种类注册表把候选小节装成一轮上下文，超限转指针。
- guide（门） 自报家门（guide）——机器照法源与盘上实况自报今日真实，全部机械抽取，不手写数字。
- severity（门） 严酷检验台账（severity）——把每次检验的严酷度与结论记进只追加账本。
- header-claims（门） 防漂门（header-claims）——头注声明与代码检查逐条对表，缺检查即红。
- enforcement-registry（门） 执法登记册（enforcement-registry）——给每条法条立执法牌：扫描器出候选、三态登记、三查对表、门禁台账判读。
- four-numbers 四数报账（four-numbers）——一条命令现算法源的四层读数：形状、双向见证、推导边、机器证明。
- plate-map 铭牌索引（platec）——把 device-plates.toml 映射成只读索引，机器维护。
- gates 总门禁（gates）——一条命令跑完三十道门；任一红即红。
- kernel-vectors 判卷机核心对照向量（kernel_vectors）——Python 法源侧实跑产出，喂 Rust 对表。
- prop-tests 公理性质测试（axiom property tests）——独立脚本，不改 tide_poc 一字。
- scaffold 设备脚手架（scaffold）——一句话规格进，五件待签草稿出。工具面纯生成器，判据不私设。
- probe 近邻探针（probe）——五层漏斗＋眼睛插座把一句话或草稿对着全册公式列近邻与追加提名。
- sih 统一入口（sih）——薄壳：读 CLI 注册表把 <名> 转发给对应工具，壳里零私设规则。
- intent-chain（门） 意图链 v0（intent_chain）——识别机器的可执行件（裁定 intent-chain-v0）。
- chat-entry（门） 人机交互入口（chat_entry）——锚点工作台＋干活循环：对话输意图→LLM/本地四件套真拆解出锚点＋判同塔去重（canon 同文照 canon、近邻走塔分，塔判异才问交叉、三格合并 same/contra/unrelated——admit＝格 same）＋质检闸拒复述→工作台可改/删/加/救回→按选中规划→自动抽上下文喂 LLM 干活（真改文件真跑检查）；历史与已否跨会话持久（core/law/chat-memory.toml）；流＝会话账投影；自主档位三档（guided 引导两停／semi 半自主一停／auto 全自主零停到交付卡，缺省 guided，退人五触发任何档照停）；问句分流批：意图先判 task|question（判官独立批：判官＝独立岗位——llm 拆解席共用一次调用 llm-shared、deep/scripted 拆解席判官自发一次独立调用 llm-solo〔chat-router 记名〕，LLM 缺席才退句末问号启发且缺席原因如实入事件），问句走答问路径出答问卡不出任务不出锚点，检查执法按落点扩展名选型、τ 纠偏留痕（tau_corrected）不判红不重试；本地四件套拆解接线批：--decomposer deep＝FT-9A 填卡器本地拆解（零 token 断网可用），判同塔补双席位（c7＋c7x5，CRITERIA-C7X5 冻结合并式：塔判同→同义、塔判异→交叉分格相反/不相关——判同塔换装批 2026-10-28 塔席换 c7-sib4ABC int8_pc），质检闸 ft10dv2 拒复述（INT-08 树良构）——全程本地。
- chat-web 人机交互入口 Web 面（chat_web）——聊天口五步流的全点击单页 Web：零键盘命令（TUI 按键语义全按钮化）、零第三方依赖（纯标准库 http.server 后端＋无构建单页内联前端，禁 npm/框架/CDN）；拆解检出接线批：--decomposer llm 真拆解＋判同塔去重＋跨会话记忆（chat-memory），已否剔除锚点灰条带〔救回〕；自主档位批：顶栏三档切换（guided 引导／semi 半自主／auto 全自主——即时生效走账）＋auto 档锚点工作台只读速览＋输入框句首临时档（「这单直接干」＝本单 auto、「这单先给我看」＝本单 guided）；问句分流批：意图先判 task|question（判官独立批：llm 拆解席判官共用一次调用、deep/scripted 拆解席判官自发一次独立调用〔chat-router 记名〕，LLM 缺席才退句末问号启发且缺席原因入事件——build_engine 生产装配自动配判官），问句走答问路径出答问卡（query.answered.llm 渲进右栏）不出任务，检查执法按落点扩展名选型、τ 纠偏留痕（tau_corrected）不判红。
- chat-tower-runner 判同塔桥（chat_tower_runner）——跑在带 onnxruntime 的解释器里的打分子进程：stdin 逐行收 JSON 请求（{"pairs": [[a, b], ...]}）→ stdout 逐行回 JSON 响应（{"scores": [s, ...]}——每对一分，clamp(dot)∈[0,1]，与 py/eyes/c7tower.py / py/intent_chain.py 的塔分数同口径）。
- chat-fill-runner 填卡器桥（chat_fill_runner）——跑在带 onnxruntime-genai 的解释器里的 FT-9A 填卡子进程：stdin 逐行收 JSON 作业（{"prompt": str}）→ stdout 逐行回 JSON（{"content": str, "n_gen_tokens": int, "truncated": bool, "clamped": bool}——E2E-V4 FillFace 信封逐字兼容）；模型件三级解析（env SIH_CHAT_FILL_WIRING → 暗格 [chat-models] → 参数件缺省）。
- chat-judge-runner 判同交叉席与质检闸桥（chat_judge_runner）——跑在带 onnxruntime 的解释器里的双角色打分子进程：stdin 逐行收 JSON 请求（{"role": "cross"|"gate", "pairs": [[a, b], ...]}）→ stdout 逐行回 JSON（cross → {"argmaxes": [int, ...]}＝c7x5 三类头；gate → {"logits": [float, ...]}＝ft10dv2 拼对高分同义）；打分接线逐字承 E2E-V4（e2e_ort_worker_v3）；模型件三级解析（env SIH_CHAT_C7X_*/SIH_CHAT_GATE_* → 暗格 [chat-models] → 参数件缺省）。
- guard 守卫（guard）——出网内容闸＋毁灭闸的执法面；判据住 core/law/guard-*.toml，代码只求值。
- seats 接入件与派席表的装载与统一解析器（seats）——模型接入两件终版执法面（.sih/keys.toml 接入件＋.sih/seats.toml 派席表）；法源只留薄政策 seat-policy。
- models 模型资产对表（models）——指纹清单总览与全量对表（list／verify）；判据住 core/law/model-assets.toml。
- redblue 红蓝对抗编排器（redblue）——同模型红蓝对抗：两席独立会话＋机械差异对表＋实验台账。
- taskbook 任务书闸（taskbook）——派工前 lint 闸＋收口 close 闸＋派单 dispatch／收稿 collect 全链，判据住 core/law/taskbook-policy.toml。
- lease 租约工具（lease）——工地（worktree）的签还执法面：现势／续约／正规取消／扫场三态。
- decision-registry 决策登记器（decision-registry）——结构化决策写入、冲突/冗余机械检查与只追加账。
- feedback 反哺通道（feedback）——码→法反哺五段：登记（三针齐备才准入）→泊界候裁→人裁候选（只产待签裁定件）→批次兑现（带批号）→对表闭账（复扫红转绿）。
- queue-consume 排队与恰好一次消费（queue-consume）——序律与消费律的执法面：排队入队／队首转准入／取消定序／幂等消费。
- model-coverage（门） 模型覆盖门（model-coverage）——代码机关的「法源通行证」四态闸。
- runtime-tests（门） 真机运行时（runtime-tests）——runtime 侧考题真跑（门「真机运行时」）。
- gate-wiring（门） 接门核验（gate-wiring）——法条↔门表接线覆盖面机核＋留红纪律（门「接门」）。
- page-ledger（门） 活页账命令行（v1 六件＋v2 init＋影子对表/退役；B 落 reindex／verify-pages 骨架，F 按 spec §12 补全）。
- lesion 病灶台账（lesion）——病灶源闭集五路＋状态机＋聚合索引纪律；人报一手记录口＋机器四路现算聚合。
- health 健康指标面（health）——六指标现算＋法源锚冻结基线＋漂移报警走人确认口＋重冻须人签。
- model-snapshot 模型快照身份面（model-snapshot）——金丝雀探针指纹＋台账读面（P0-5，2026-12-01）。
- evolution 触发器（evolution）——巡检二级制＋优先级仲裁＋容量阀＋涉法只建议＋idle 合法态。
- layer-loading 装载对表闸（layer-loading）——册↔码机器对表（ONT-03「总台独拼」组合声明）。
- sync-manifest 同步对表器（sync-manifest）——同步清单与 git 实况机械对表；散文清单退役（止血件）。
- assay-support 鉴之经验支撑交付面投影（assay-support）——从既有机器面只读采集，渲一份可审计的事实面。
- render-philosophy-patch 哲学反哺 patch 渲染设备（render-philosophy-patch）——把采纳的草案渲成 unified diff，供用户亲套。
- roadmap-view 路线现算视图（roadmap view）——三层活账现算一页路线：账变视图变，账不动视图不动（只读，零写回流）。
- ledgerdb 台账 SQLite 底座（ledgerdb）——事务只追加＋哈希链＋旧账导入对表；S1 基建批，不切读者。
- page-ledger-extverify 活页账外部独立验证器（page_ledger.extverify）——只凭导出物裸跑验真（spec v2 §7，C 席）。
- work-dedupe 工作判重语义候选器（work_dedupe）——L2 词族＋L3 塔/眼提名，**只列不判**。
- formula-link（门） 语句链接闸（formula-link）——定理类型必须就是同一棵 AST 渲染出的公式类型。
- runtime（runtime 未收编·指针行） sih 运行时（多代理改代码 MVP）——三个 AI 在一份真 git 克隆里干活：写手提补丁、落盘员打进会话分支、独立验收员跑测试；提交进历史前必须人签字。
- bench（runtime 未收编·指针行） 题库跑批器 CLI（sih bench）——题库总览／备靶场／金标自验／语义闸／干跑／真模型档／成绩账／日报。
- bench-report（runtime 未收编·指针行） 日报投影（sih bench report）——两本账并排计数，说清「当天真正跑了什么」。

## 克隆者须知

克隆后第一件事：git config core.hooksPath py/hooks（提交执法面在位——没有已签核包的提交进不了仓，RUL first-flight）。自验一条命令：python3 py/gates.py（全套门禁；证书门要 PATH 有 lean、真机对表与内核对表门要 PATH 有 cargo——gates 自动找 ~/.elan/bin 与 ~/.cargo/bin）。统一入口：python3 py/sih.py 无参即列全部命令。runtime/ 目录是另一作用域（他窗在制、未跟踪），本仓工具不碰。本件（AGENTS.md）是生成物：改叙述走 core/law/agents-template.toml（随裁定），手改本件即自报门红；本件里的数字是渲染时现抽的，重渲即随盘换血，不存在「AGENTS 里的旧数字」。
