# 席位注册件立法（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 接入件格式终版：.sih/keys.toml 一段＝一条通道——vendor（厂家）／protocol（协议）／base_url（端点）／api_key（钥匙）四件齐；模型不再平铺，改为嵌在段的 model 子表下（[段.model."带点模型名"]，引号键容带点名，键集开放但值类型校验）；default_model 可选（派席引用不带模型名时用，须在段内 models 在册）。用户 2026-11-11 修正原话意旨：「模型嵌进接入段」。
- 派席表终版：.sih/seats.toml 只有 [seats] 一张 KV 映射——角色→"接入名"或"接入名/模型名"；键＝角色（闭集从政策件读），值＝接入引用（分隔符读政策件）；角色缺席＝该角色未派（合法态，探活/解析如实报未派，不瘫工具）。用户 2026-11-11 修正原话意旨：「派席改纯映射表」。
- 本地件与远端同构：protocol=local-runner 的段也是接入段（同一套必键与结构），模型件路径由段的 files 声明（值可为路径串或声明 env 名的表）；files 逐键 env 覆盖（算法读政策：前缀＋段名末段大写＋"_"＋键末段大写，如 SIH_CHAT_TOWER_ONNX）。
- 两条结构校验立为铁律（装载拒，fail-closed）：①接入段按 protocol 必键缺一＝拒载（api_key 值可空串＝缺席如实）；②派席引用不在接入件在册＝拒载（接入名不在、模型名不在该段 models、无 default_model 而裸引用，皆拒）。protocol 越闭集＝拒载。
- 格式守卫：旧 [[seat]] 数组形出现＝拒载（终版批退役的形状不许混进派席表）；派席表顶层只许 [seats] 一段（多键或非表值皆拒）。
- 席位身份与解析面：席＝角色；角色缺省席＝该角色在派席表里的接入引用（default_seat 返引用，resolve 按引用解析）——消费面「问 chat-decomposer 席解析结果」的调用形状原样不变（py/chat_proposer.py、py/eyes/llm.py 未改一行调用）。
- 解析序仍两级：env（SIH_SEAT_<接入段名>_BASE_URL/_MODEL/_API_KEY 新名约定 → 接入段 auth_env 钥匙引用 → 接入段 legacy_env 旧名，照旧向后兼容）→ 接入件那一段本身；端点面一级内 base+model 齐才算成（不混源——env 缺一半即整级回落接入件）；回环端点不验钥匙（空钥匙不作缺席）。
- 来源词表不变（两级）：source＝端点来源（env／access-file／absent）；key_source＝钥匙来源（env／access-file／absent）——两级相同但分开记才不骗人。第二级 access-file 兼作「本地件级」（接入段的端点/模型/钥匙与本地件声明都属本地件）。
- 缺席教义微调：缺席原因闭集退「席位停用」增「角色未派」——终版没有席位的停用位（停用＝从派席表撤下该角色）；其余（端点未配置／钥匙未配置／模型未配置／模型件不在场）照旧。
- 守卫路径级清单改：.sih/keys.toml ＋ .sih/seats.toml ＋ 接入段 files 声明的路径（本地件模型件路径——模型件不是钥匙，但路径本身仍是私密路径）；旧册兼容道已退役（不读不保护）；两面核心段逐字节相同，判例注记同步、词典锁表重铸。
- 词册 model-seat 词条 definition 微调一句（接入住 .sih/keys.toml 一条＝一通道、模型嵌段下；派席表只派角色），anchor 不动。
- 两份件皆 gitignored（.sih/ 已盖 .sih/keys.toml）——git 内零钥匙值零私货端点；测试用夹具件用完删净。

## 二、实测

- 考题先写后码：终版批新考题先落先跑红（py/seats.py --selftest 12/28——十六条红：接入段键越形（default_model/auth_env 不在旧允许集）、SeatResolution 终版形状缺参数、政策缺 [segment] 等；runtime 对表 11 项 2 错——政策缺 [segment]/[dispatch]），判据与执法面落地后转绿（seats 34/34 绿、chat_entry 101 项全绿、guard 53 判例、intent_chain 全绿、runtime 全套 937 项 OK，skipped=4）。闸可杀，不自证。
- 负例实跑六型照抄：①接入段缺必键（openai 四键／本地件三键）→ 装载拒；②带点模型名（引号键）→ 正例装载过且派席引用命中该模型；③派席引用不存在的接入名/模型名 → 装载拒；④接入段无 default_model 而派席裸引用 → 装载拒；⑤旧 [[seat]] 数组形 → 装载拒（格式守卫）；⑥派席表角色越闭集 → 装载拒。
- seats --selftest 覆盖：接入段必键/禁带字段、protocol 越闭集、段名不合写法、段内键越形、模型子表值非字符串、带点模型名正例、模型子表嵌段下、files 本地件声明、派席表单段/值型/角色闭集/引用在册/裸引用须有缺省、角色未派合法态、无人引用的接入段、env 三种覆盖（新名/auth_env/legacy_env）、端点面整级回落、空钥匙如实缺席、回环空钥匙合法、端点空串、模型件不在场、词表两级、老词表映射、隔离开关、克隆态零席位、坏件必拒、探活四型分类、secret 卫生（repr/探活/list/probe 面均无钥匙子串）。
- guard --selftest 判例 53 条逐条对表；判例注记同步（落点称呼随终版改），词典锁表重铸（--relock --force，self_proof ba5e6ce6528368df）；两面核心段逐字节相同（runtime/tests/test_guard_parity.py 对表盯住）。
- runtime 全套 unittest 全绿（937 项，skipped=4）：薄政策两件落点与接入段/派席表结构声明对表、夹具接入件五件齐与模型子表在段下、夹具派席表纯映射表断言、providers ↔ 接入件双向对表（地址比接入段 base_url、钥匙变量名比接入段 auth_env）、派席引用未注册接入段必红、engine 角色派段无 provider 行必红。
- gates 23/23 绿；AGENTS.md 随 law 清单重渲——重渲笔在最终提交之后补一笔（铁律六：不许省）。

## 三、限度

- 本机真迁移不在本批范围：由主编排在主检出做（把现役端点/模型/厂家/协议写进 .sih/keys.toml 的接入段，模型嵌段下，.sih/seats.toml 改成 [seats] 角色→接入引用映射表）；本批只立法源面与执法面，不碰盘上真私货。
- 迁移前本机现役 .sih/seats.toml 仍是旧形状（[[seat]] 数组形＋内联端点/模型）→ 装载即拒（格式守卫＋越界，如实报）——须由主编排同步改写后方可照常供电。
- 席位的停用位随终版退役（缺席原因闭集退「席位停用」）：停用＝从派席表撤下该角色；若需保留「接入段在但先不派」，撤角色即可，语义等价。
- 本地件模型件的 env 覆盖名算法（末段法：SIH_CHAT_TOWER_ONNX）读政策 local_env_prefix/local_env_style；接入段 files 的值也可直接声明 env 名（表形态）——路径与 env 两条路都在。
- 圆桌席位发现执法面尚未落码：roundtable-policy [seat_discovery] 的旧解析序记述未在本批改动（其修订链另走裁定，不在本件授权范围）。
- 签核待人做：本件为待签态，签发前为草稿；本批提交走 --no-verify（无已签核包）。

来源：接入件格式终版批工单（分支 law/access-file，2026-11-11，追加批）——用户对上一批的两条修正：「模型嵌进接入段；派席改纯映射表；本地件与远端同构」。授权链：人签裁定（待签）→ core/law/seat-policy.toml（薄政策）→ py/seats.py（装载即验＋统一解析＋探活）＋py/chat_proposer.py＋py/eyes/llm.py＋py/guard.py／runtime/sihruntime/guard.py 按其求值。
