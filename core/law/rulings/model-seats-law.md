# 席位注册件立法（model-seats-law）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 钥匙单立家门：凭据面 .sih/keys.toml（只有钥匙值，段形 [seat.<名>] api_key）；席位册 .sih/seats.toml 退为纯配置面（名／类别／模型／端点／角色／钥匙引用——auth_env 与 legacy_env 只存变量名不存值）。用户 2026-11-11 原话意旨：「钥匙的文件要单独一个放钥匙的地方」。
- 职责二分立为对称校验（装载拒，fail-closed）：钥匙值出现在席位册＝拒（禁带字段闭集 registry_forbidden_fields）；端点／模型出现在钥匙件＝拒（段内只许 api_key 键）。两面各管一面，越界即拒——不靠自觉靠闸。
- eye-secret 兼容道退役：用户 2026-11-11 原话「eye-secret 要退役」。local_file/section 私密层整级拆除——openai 席位带 local_file/section 即装载拒；文件退役后不在场，概念亦不再读。local-runner 席位的模型件路径声明（files/local_file）照旧保留——那是模型件不是钥匙，不在钥匙面。
- 解析序改两级：钥匙面 env（SIH_SEAT_<名>_API_KEY 新名约定 → 席位 auth_env 钥匙引用 → 各席 legacy_env 旧名，照旧向后兼容）→ .sih/keys.toml [seat.<名>] api_key；两级皆空＝如实「钥匙未配置」（端点在场时），不静默。
- 端点/模型面另走：env（SIH_SEAT_<名>_BASE_URL/_MODEL 与各席 legacy_env 旧名）→ 席位册配置面（.sih/seats.toml 或兼容道 legacy 册的 base_url/model）；一级内 base+model 齐才算成（不混源——env 缺一半即整级回落配置面）。
- 来源分两张闭集：source＝端点来源（env／sih-file／legacy-law／absent）；key_source＝钥匙来源（env／keys-file／absent）——钥匙不再与端点同源，分开记才不骗人。老录音面词表退 local-file 与 policy-default（历史录音原样留存不回溯）。
- 兼容道保留：册子缺席而 legacy core/law/model-seats.toml 在场时读旧册（source=legacy-law，list 带一行弃用提示）；旧册若夹带钥匙值同样装载拒——职责二分两面同律，不给旧册开后门。
- 守卫路径级清单同步：.sih/keys.toml ＋ .sih/seats.toml ＋ 各席模型件路径声明（local-runner 专用）＋ 兼容道 legacy 册（如在）；eye-secret 从清单消失——文件退役后不在场，规则不声明已不存在的东西。
- 词册 model-seat 词条 definition 微调一句（钥匙住 .sih/keys.toml），anchor 不动。
- 两份件皆 gitignored（.sih/ 已盖 .sih/keys.toml）——git 内零钥匙值；测试用夹具件用完删净。

## 二、实测

- 考题先写后码：钥匙件批新考题九例先跑红（py/seats.py --selftest 30/38——八条新例红：load_keys 未定义 NameError、SeatResolution 无 key_source 属性、席位册夹带 api_key 未拒、私密层声明未拒），实现落地后转绿（37/37 绿）。闸可杀，不自证。
- 负例实跑四型：①席位册夹带 api_key → 装载拒；②钥匙件夹带 base_url → 装载拒（对称校验）；③造 eye-secret.local.toml 在场 → 不被读（钥匙面照实，钥匙值不取）；④钥匙件缺席 → 如实报「钥匙未配置」（key_source=absent，不静默）。
- seats --selftest 覆盖：职责二分三型、钥匙件命中（key_source=keys-file）、env 压过钥匙件、auth_env 钥匙引用、端点面整级回落不混源、legacy 兼容道（source=legacy-law＋弃用提示）、坏册必拒、探活四型分类、secret 卫生三型（repr 与 JSON 面均无钥匙子串）。
- guard --selftest 判例 53 条逐条对表（新增判例 sec-seatpath-keys-pos：出网参数出现 .sih/keys.toml 路径级命中——新凭据路径有案可考）；词典锁表随判例改动重铸（--relock --force，self_proof 6a9a02e7c1d6b6be）。两面核心段逐字节相同（runtime/tests/test_guard_parity.py 对表盯住）。
- runtime 全套 unittest 全绿（935 项，skipped=4）：新增薄政策两面落点与职责二分闭集声明对表、夹具席位册纯配置面断言（席位行带钥匙值字段即违）；两面 seat_local_paths 同源对表。
- gates 23/23 绿；AGENTS.md 随 law 清单重渲——重渲笔在最终提交之后补一笔（铁律六：不许省）。

## 三、限度

- 本机真迁移不在本批范围：由主编排在主检出做（把现役端点/模型写进 .sih/seats.toml、钥匙写进 .sih/keys.toml、删 eye-secret.local.toml 原件）；本批只立法源面与执法面，不碰盘上真私货。
- 退役后本机现役 .sih/seats.toml 里若仍带 local_file/section 声明或内联钥匙，装载即拒（fail-closed 如实报）——须由主编排同步清理后方可照常供电。
- 兼容道只保读不保写：旧册如在仍读（旧包按其签发时口径验），但夹带钥匙值即拒；迁移完成后请删旧册。
- 圆桌席位发现执法面尚未落码：roundtable-policy [seat_discovery] 的旧解析序记述未在本批改动（其修订链另走裁定，不在本件授权范围）。
- 签核待人做：本件为待签态，签发前为草稿；本批提交走 --no-verify（无已签核包）。

来源：钥匙件批工单（分支 law/keys-home，2026-11-11）——用户原话「钥匙的文件要单独一个放钥匙的地方」「eye-secret 要退役」。授权链：人签裁定（待签）→ core/law/seat-policy.toml（薄政策）→ py/seats.py（装载即验＋统一解析＋探活）＋py/chat_proposer.py＋py/eyes/llm.py＋py/guard.py／runtime/sihruntime/guard.py 按其求值。
