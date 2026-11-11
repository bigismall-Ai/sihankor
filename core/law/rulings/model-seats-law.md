# 席位注册件立法（model-seats-law）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 席位册搬家：模型接入的席位册（席位清单、端点、模型名、钥匙）从 core/law/model-seats.toml 搬进 .sih/seats.toml（仓配置面·机器本地·整件不进 git）；law 侧只留薄政策 core/law/seat-policy.toml（指纹前缀 sp:，修订链零条，加载即验失败关闭，代码零闭集字面量）。
- 两面分工立为铁律：.sih/ 管「这台机器的事」（名单、端点、模型名、钥匙）；law 管「这个仓的法」（解析序、闭集、缺席教义、册子落点、探活判据）。
- 旧册 core/law/model-seats.toml 出 git——席位数据行不进 git；兼容道保留：册子缺席而旧册在场时读旧册（source=legacy-law，list 输出带一行弃用提示），旧包按其签发时口径验，不回溯追改。
- 解析序改四级：env（SIH_SEAT_<名>_BASE_URL/_MODEL/_API_KEY 与各席 legacy_env 旧名，继续认）→ 席位册内联（册行自带 base_url/model/api_key，钥匙可内联）→ 本地私密层（local_file+section，照旧）→ 缺省空＝如实缺席；旧 policy-default 一级退（册内联并入册级）。
- source 闭集改为 env／sih-file／local-file／legacy-law／absent；缺席原因闭集（端点未配置／钥匙未配置／模型未配置／模型件不在场／席位停用）与探活判据照旧，承 DecomposerAbsent 口径。
- 克隆态教义：册子与兼容道皆不在场＝零席位＝如实缺席，系统照跑（剧本兜底），不许 fail 整个工具；引用未注册席位名／未派席角色仍 fail-closed 拒。
- 钥匙内联合法：整件不进 git（.gitignore 已册 .sih/），故 .sih/seats.toml 可内联 api_key；law 侧任何文件不得含钥匙或私货端点。
- 守卫词典不搬：core/law/guard-secrets.toml 的路径级规则只改现读源（薄政策定落点 .sih/seats.toml＋各席 local_file 声明＋兼容道旧册如在），语义不变——出网参数出现这些路径＝命中；两面核心段逐字节相同。
- 册子根目录可由薄政策声明的环境变量覆盖（SIH_SEATS_ROOT——测试与多仓场景用；只换根，不换落点，缺省＝仓根）：落点仍由政策定，代码不私设路径。
- 消费面收拢照旧：chat 四席与 eye-llm 的端点解析经 py/seats.py 求值；册子不在场或角色未派席时一律如实缺席「端点未配置」，不瘫工具。
- 词册 model-seat 词条 definition 更新一句（家＝.sih/seats.toml），anchor 不动。

## 二、实测

- 考题先写后码：搬家批新考题先跑红（12 条红——装载器 API 在位前一律红），实现落地后转绿（py/seats.py --selftest 29/29 绿）。
- seats --selftest 覆盖：克隆态零席位（list 照跑、引用仍拒）、.sih 内联钥匙解析、解析序三级（env 压册内联、册内联压私密层、私密层命中）、旧 env 名兼容、legacy 兼容道（source=legacy-law＋弃用提示）、闭集越集拒、坏册必拒（同名撞／local-runner 带 auth_env／坏 TOML）、探活四型分类、secret 卫生三型。
- 篡改负例实跑：.sih/seats.toml 写坏（未知 kind／角色越闭集／缺省席指未注册席位）→ 装载拒；薄政策缺 [resolution] → 拒（加载即验失败关闭）。
- 克隆态负例实跑：临时目录造无 .sih 无 legacy 的环境 → seats list 零席位如实缺席（原因：端点未配置），chat_entry --selftest 该环境照跑（101 项全绿，席位段端点解析返空不瘫）。
- guard --selftest 判例 52 条逐条对表（路径级判例改用册子落点 .sih/seats.toml），词典锁表随词典改动重铸。
- runtime 全套 unittest 全绿（933 项）：新增 law 侧旧册不在场、薄政策声明落点、夹具对表四型坏册必红、两面 seat_local_paths 同源四查；CLI 真 curl 负例改挂临时席位册（旧 env 名须经席位自己的 legacy_env 映射才认——册子搬走后不认，退回克隆态如实缺席）。
- gates 23/23 绿；AGENTS.md 随 law 清单重渲。

## 三、限度

- 本机真迁移（把现役席位清单与端点写进主检出 .sih/seats.toml）不在本批范围，由主编排做；本批只立法源面与执法面。
- 兼容道只保读不保写：旧册如在仍读（旧包按其签发时口径验），但不再维护；迁移完成后请删旧册。
- 圆桌席位发现执法面尚未落码：roundtable-policy [seat_discovery] 只留指针（册子落点＋兼容道另立键），修订链两条。
- runtime providers.toml 只补 seat 注记（地址与钥匙变量名），本批不动其装载机制。
- 签核待人做：本件为待签态，签发前为草稿；本批提交走 --no-verify（无已签核包）。

来源：席位册搬家批工单（分支 law/sih-conf，2026-11-11）——用户原话「席位册搬进 .sih/（机器本地·不进 git），law 侧只留薄政策」。授权链：人签裁定（待签）→ core/law/seat-policy.toml（薄政策）→ py/seats.py（装载即验＋统一解析＋探活）＋py/chat_proposer.py＋py/eyes/llm.py＋py/guard.py／runtime/sihruntime/guard.py 按其求值。
