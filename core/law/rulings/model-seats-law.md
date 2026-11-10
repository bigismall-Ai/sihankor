# 席位注册件立法（model-seats-law）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 立席位注册件 core/law/model-seats.toml 为模型接入的**唯一配置面**：此前四处散装（eye-secret.local.toml [llm]／eye-onnx.local.toml [chat-models]／runtime providers.toml＋SIH_* 环境变量／roundtable-policy [seat_discovery]）收拢为一张席位表＋统一三级解析。
- 席位字段闭集：name（仓内唯一）、kind（openai-compatible｜local-runner）、model、auth_env（钥匙环境变量名，只写名不写值；local-runner 恒空）、local_file＋section（本地私密层落点，缺省 seats.local.toml [seat.<名>]）、roles（七值闭集）、enabled；openai 席位另可声明 legacy_env 旧名映射，local-runner 另声明 files 模型件键。
- 三级解析全席统一（承 eye-policy [c7]／RUL eye-endpoint 口径）：env（SIH_SEAT_<名>_* 新名优先，legacy_env 旧名继续认——向后兼容）→ 本地私密层 → 注册件缺省（base_url 半私密可留空，空＝缺席）；解析结果带 source 闭集（env／local-file／policy-default／absent）与缺席原因闭集（端点未配置／钥匙未配置／模型未配置／模型件不在场／席位停用——承 DecomposerAbsent 口径）。
- 用户现役暗格 eye-secret.local.toml 一个字节不动：opencode-go 席位声明 local_source 指向其 [llm] 段。
- roundtable-policy [seat_discovery] 席位发现语义迁入本注册件（语义不变：env→本地→缺省），修订链 [[superseded]] 声明；旧暗格段 [seat-models] 退役，落点改 seats.local.toml [seat.<名>]。
- 消费面收拢：chat 四席（拆解/判官/答问/干活，经 chat_proposer 底座）与 eye-llm-judge 端点解析改经 py/seats.py 求值；本地三件套（chat-fill/chat-tower/chat-judge）桥件装载面照旧（路径解析照 [chat-models] 现状），注册件记其主路三级供点名与探活。
- 新增 CLI「sih seats」（list 全席位一表／probe 逐席真探活）：探活结果闭集 {alive、未配置、端点不可达、钥匙无效、钥匙过期、端点报错}——401/403 响应体 type 字段分类（如 api_key_expired→钥匙过期），分类不了的进「端点报错」留原文摘要；绝不打印钥匙值（可印 sha256 前 12 位指纹）；探活不写任何账。
- 加载即验失败关闭：kind/role/source/缺席原因越 [schema] 闭集、字段缺、同名撞、local-runner 带 auth_env、openai 席位带 files 即拒。

## 二、实测

- seats --selftest 负例五型全红得起：未注册席位名 fail-closed 拒；enabled 的 openai 席位三级全空如实报缺席原因（不静默）；mock 401 api_key_expired 分类「钥匙过期」（不打真端点）；list/probe 输出断言不含钥匙子串（secret 卫生）；注册件 malformed（未知 kind／撞名／local-runner 带 auth_env）装载拒。
- chat_entry --selftest（含席位新检）与 intent_chain --selftest 照绿；runtime 全套含新增对表测试（providers 引用的 seat 必在注册件、engine 角色席位必有 provider 对应）。
- 真端点探活只打本地（127.0.0.1 不可达口／未起 8220）与 mock；opencode 现役钥匙过期分类验证用真钥匙探一次 GET /models（GET 不产生 completion 费用）。

## 三、限度

- runtime 内部装载机制（engine._load_providers／SIH_BASE_URL 老路）本批不动：providers.toml 只补 seat=<名> 注记＋对表测试。
- eye-policy [llm] endpoint/model 退位给注册件（字段保留空缺省不删——改 eye-policy 属另一修订）；预算与超时（budget_calls/budget_tokens/timeout_seconds）仍住 eye-policy，非席位面。
- 本地三件套桥件的暗格 [c7] 换装前共席位兜底一级（chat_tower_runner 四级解析末位）不在注册件建模——桥件装载面照旧，注册件只记主路三级。
- engine／roundtable 两角色首版不派缺省席（圆桌现空置；engine 走 runtime providers 对表），派席走后续裁定。

来源：{'source': '来源：席位配置批工单（分支 law/model-seats，2026-11-11）——用户原话「模型接入不该塞在暗格补丁里，要像其他 agent 框架一样有一个正式的模型接入配置」。'}
