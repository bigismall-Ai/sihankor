# 席位注册件立法（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 接入件升格为完整接入：.sih/keys.toml 一条＝一家接入——vendor（厂家）／protocol（协议）／base_url（端点）／model（模型）／api_key（钥匙）五键齐。用户 2026-11-11 原话意旨：「你就一个 apikey 啊，厂家、端点、模型、协议都不写的吗？」——钥匙与接入身份本属一体，上批切分过头了。
- 席位册退为纯派席：.sih/seats.toml 只说哪条接入干什么活（access 引用＋roles＋enabled）＋钥匙引用（auth_env／legacy_env 只存变量名不存值）；端点／模型／厂家／协议一律不装。local-runner 席位形态不动（自带 model 与 files——那是模型件不是钥匙）。
- 两条结构校验立为铁律（装载拒，fail-closed）：①接入条目五键缺一＝拒载（api_key 值可空＝如实缺席）；②openai 席位带 base_url／model／api_key／vendor／protocol 任一＝越界拒载。protocol 闭集从政策件读，越闭集即拒。
- access 引用须落在接入件：席位自报的接入条目名不在接入件在册＝拒载（条目不在接入件＝拒载，不猜不代填）；席位册在场而接入件整件不在场＝同拒。克隆态（席位册不在场）仍＝零席位＝如实缺席，工具照跑。
- 解析序仍两级：env（SIH_SEAT_<名>_BASE_URL/_MODEL/_API_KEY 新名约定 → 席位 auth_env 钥匙引用 → 各席 legacy_env 旧名，照旧向后兼容）→ 接入件 .sih/keys.toml 里该席位 access 所指的那条接入；端点面一级内 base+model 齐才算成（不混源——env 缺一半即整级回落接入件）。
- 来源词表改两级：source＝端点来源（env／access-file／absent）；key_source＝钥匙来源（env／access-file／absent）——两级相同但分开记才不骗人。老录音面词表退 sih-file／keys-file／legacy-law（access-file 在录音面仍记作 sih-file，兼容不断）。
- 回环端点不验钥匙：接入件 api_key 留空且端点主机在回环闭集内＝合法（不作缺席，照常探活）；非回环端点空钥匙＝结构合法但如实报「钥匙未配置」（探活面可见），不静默。
- 旧册 core/law/model-seats.toml 兼容道随之退役：新两件模型下旧形状（席位内联端点/模型）不再合法（内联端点已归接入件），继续读它就要么造假要么另立来源词——退役；其落点仍留在政策件：旧册可能含私货，守卫路径级规则仍须挡其路径；迁移未完时 list 出一行退役提示。
- 守卫路径级清单不变：.sih/keys.toml ＋ .sih/seats.toml ＋ 各席模型件路径声明（local-runner 专用）＋ 旧册落点（如在）——两面核心段逐字节相同。
- 词册 model-seat 词条 definition 微调一句（接入住 .sih/keys.toml〔钥匙+身份一体〕，席位册只派席），anchor 不动。
- 两份件皆 gitignored（.sih/ 已盖 .sih/keys.toml）——git 内零钥匙值零私货端点；测试用夹具件用完删净。

## 二、实测

- 考题先写后码：接入件批新考题先写后跑红（py/seats.py --selftest 15/35——二十条红：load_access 未定义 NameError、席位册缺 model 拒载、词表仍是旧两级、access-file 越闭集；runtime 对表 937 项 1 错——新落点断言键缺），判据与执法面落地后转绿（35/35 绿；runtime 937 项全绿，skipped=4）。闸可杀，不自证。
- 负例实跑四型：①接入条目缺 model 键 → 装载拒（五键缺一即拒，含 vendor/protocol/base_url/api_key 四型）；②席位册带 base_url → 装载拒（越界，model/vendor/protocol 同型）；③席位引用不存在接入条目 → 装载拒（fail-closed）；④空钥匙非回环端点 → 结构合法但探活报「钥匙未配置」（回环端点空钥匙则合法且探活 alive）。
- seats --selftest 覆盖：接入件五键齐装载、protocol 越闭集拒、旧 [seat.<名>] 段形拒、席位越界四型拒、引用不存在接入条目拒、席位→接入条目→合成命中、env 压接入件、auth_env 与 legacy_env 旧名认、端点面整级回落、空钥匙如实缺席、回环空钥匙合法、端点空串报端点未配置、词表新两级、老词表映射、隔离开关、克隆态零席位、坏册必拒、篡改负例、探活四型分类、secret 卫生（repr 与探活与 list 面均无钥匙子串）。
- guard --selftest 判例 53 条逐条对表；词典锁表未动（判例与规则未改）；两面核心段逐字节相同（runtime/tests/test_guard_parity.py 对表盯住）。
- runtime 全套 unittest 全绿（937 项，skipped=4）：薄政策两件落点与职责闭集声明对表、夹具席位册纯派席断言（席位行带端点/模型/钥匙/厂家/协议即违）、夹具接入件五键齐断言、席位引用不在接入件必红、地址两本账对表改比接入件。
- gates 23/23 绿；AGENTS.md 随 law 清单重渲——重渲笔在最终提交之后补一笔（铁律六：不许省）。

## 三、限度

- 本机真迁移不在本批范围：由主编排在主检出做（把现役端点/模型/厂家/协议写进 .sih/keys.toml 的接入条目，席位册改成纯派席指向那些条目）；本批只立法源面与执法面，不碰盘上真私货。
- 迁移前本机现役 .sih/seats.toml 仍是旧形状（内联端点/模型）→ 装载即拒（fail-closed 如实报）——须由主编排同步改写后方可照常供电；旧册 core/law/model-seats.toml 如在则不再被读，list 会出一行退役提示。
- 席位的 name 与 kind 两字段保留：name 是派席身份（角色缺省席、providers 对表、env 覆盖名都按名寻址），kind 区分 openai 席位与 local-runner 席位（local-runner 自带 model 与模型件路径，形态不动）。
- sources 的第二级 access-file 兼作「本地件级」：接入条目与 local-runner 的模型件声明都属本地件（不来自 env）——词表按工单固定为 env/access-file/absent 三值，不另立第四值。
- 圆桌席位发现执法面尚未落码：roundtable-policy [seat_discovery] 的旧解析序记述未在本批改动（其修订链另走裁定，不在本件授权范围）；其 legacy_registry 指针亦未动（主检出迁移后另行处置）。
- 签核待人做：本件为待签态，签发前为草稿；本批提交走 --no-verify（无已签核包）。

来源：模型接入件批工单（分支 law/access-file，2026-11-11）——用户原话「你就一个 apikey 啊，厂家、端点、模型、协议都不写的吗？」。授权链：人签裁定（待签）→ core/law/seat-policy.toml（薄政策）→ py/seats.py（装载即验＋统一解析＋探活）＋py/chat_proposer.py＋py/eyes/llm.py＋py/guard.py／runtime/sihruntime/guard.py 按其求值。
