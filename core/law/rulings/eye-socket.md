# 眼睛插座立制（probe 感知面可插拔：定排者恰一只＋提名者 0..N，工具面＋政策件扩展，零公式改动）

本件是裁定叙事的冷档；法源件只留裁定指针。本件已签发。

## 一、插座口径（py/eyes/，接口与角色二分）

- 统一接口 `nominate(query, corpus) -> [{fid, score, why}]`：query＝{expr, text, label, gloss, claim}（草稿分件），corpus＝probe 面（face）现成的 [{fid, text, vec}]；返回提名清单。插座只验形与在册（fid 不在册＝提名越册＝该眼全数弃用），不判提名好坏——只列不判的口径从漏斗延到眼睛。
- **角色二分**：定排者（ranker）恰一只在役——必须 deterministic（结果可逐字节重算），**非确定设备注册为定排者＝加载即拒**（注册表校验＋政策件校验双闸，负例自证）；提名者（nominator）0..N 只——允许 anchored（锚定非确定：录音可回放即可）。定排者出全册排序（热集与机器清单的地基），提名者只做追加提名（热集的扩员来源）。
- 首装三只（各一张铭牌 core/law/device-plates.toml，spec 写明 role／determinism／cost／落点；值守面 watch=gate:核签＝核签门每批经 probe 热集／签核包近邻节／冻结考题组实跑）：
  - `eye-ngram`（free／deterministic／ranker，落点 py/eyes/ngram.py）——probe 批 L5 v1 **原班迁入，行为不变**：算法规格串与铭牌哈希逐字承自 RUL probe-layers（sim:2e2bbd70a9239285），自检含「定排者榜与旧口径直算逐字节同」回归件；
  - `eye-scripted-judge`（free／deterministic／nominator，落点 py/eyes/scripted.py）——剧本演员：按「同构跨域」规则提名，**规则住数据件** py/eyes/fixtures/scripted-rules.toml（正则命中草稿文本→提名在册 fid＋why，代码零私设规则；现两条：「只记引用／只存引用」→EVI-03、「花费复算」→CTX-10）；
  - `eye-llm-judge`（premium／anchored／nominator，落点 py/eyes/llm.py）——openai-compatible 端点借眼提名「同构跨域」近邻；端点住配置件（默认 http://127.0.0.1:8220/v1，同 runtime providers 接法：/chat/completions、temperature 0、x-opencode-session 头）。
- `--eye <名>[,..]` 临时换眼：只许选在册眼睛、选单须含恰一只定排者（未知名拒、纯提名者拒）；只作用于 probe 单趟 CLI 跑，签核包永远按政策默认军出。
- 热集＝定排者前 hot_k 名（首名须过地板线 floor_sim，否则定排者面空）∪ 各提名者的追加提名（去重；同一 fid 多眼提名则 via 并记）。缺席眼不占席。

## 二、配置件与修订链（core/law/eye-policy.toml）

- 承重配方全住本件（代码只求值）：默认 ranker、默认 nominators 名单、hot_k=3、floor_sim=0.02、[llm] 端点/模型/超时/预算上限（budget_calls=4、budget_tokens=8000，每场会话）、冻结考题组路径。
- **改默认＝修订**：指纹＝本件全文哈希（机器派生 ep:3832d907e534acfe，不写字面量 version，照公理册规矩）；修订链 [[superseded]] 同 signoff-policy §五口径（被取代版本指纹入链、老包按其签发时口径验、零追改），链上当前零条（首版）。
- **同数双对表**：hot_k 与 floor_sim 必须与 signoff-policy [neighbors].hot_topk/floor_sim 同数——两本账各说各话即拒载（加载即拒，不留走私道）。[neighbors].topk=8 仍是机器清单（自愿处置限此）的尺，与本件的 hot_k（必处置面的尺）分工明确。
- signoff-policy.toml 本批**零改动**（近邻节内部扩员不改 [packet] 字段闭集；政策指纹 sp:857985d970ac980d 不换版，存量 26 包 26 签零追改照绿）。

## 三、成本档与走网关入账、缺席降级

- 成本档闭集 free｜cheap｜premium 住铭牌 spec（首装三只用 free/premium/free；cheap 留档未用）。
- LLM 眼的模型调用走 openai-compatible HTTP 面（同 runtime providers 现有接法，读 runtime/sihruntime/providers.py 抄的 URL 形/头部/temperature 0；runtime 会话网关 bin/sih run 不开——probe 是法源侧工具，不开会话副作用，只借同一端口与接法）。**模型调用入账**：每次调用的原始响应落录音面 generated/model/eye-recordings/（文件名＝响应哈希 rh:＋sha16(查询哈希＋原文)，自洽可验；带 endpoint/model/usage_tokens），提名进签核包时带 response_hash——审计回放读录音对表。premium 档的真金白银由预算上限事前拦（超限＝缺席「预算上限」）。
- **缺席降级**（probe 永不因借眼而瘫）：端点不可达／端点报错／预算越限＝提名者自动缺席并如实报「缺席」（缺席理由闭集，记进眼睛清单）；响应不合形＝拒用（该眼提名全数弃用）。本批实测端点 127.0.0.1:8220 不可达（连接拒绝）——eye-llm-judge 全程如实缺席，probe 与签核包照常出。
- 眼睛清单（eye id＋单眼铭牌哈希 np:＋缺席如实记）记进 probe 输出与签核包近邻节 neighbors.eyes——换眼／换铭牌／缺席变迁对表即知，不静默。

## 四、冻结考题组与审计（红线六适配）

- 冻结考题组住数据件 py/eyes/fixtures/frozen-set.toml（路径住 eye-policy）：固定输入→各眼必须给的期望提名。四题：FS-1＝AGT-13「上下文只记引用」→eye-scripted-judge／eye-llm-judge 须提 EVI-03 且定排者热集**不得**含 EVI-03（追加提名承重证明）；FS-2＝AGT-14「花费按上下文复算」→定排者榜首必须 CTX-10（行为不变 sanity）；FS-3／FS-4＝两道纯负例（番茄炒蛋／天气预报——各提名者必须提空、定排者热集空）。**每批全跑**（核签门经 signoff check→eyes.run_frozen_set 实跑）：定排者每题双跑 diff 零＋期望榜对表；anchored 眼按录音 diff——端点可达＝真跑比 live 录音（漂移即红，重录走裁定），不可达＝缺席如实＋读夹具证（fixture=true 录音，剧本演员代跑通路；不在则代跑生成一份——通路有证，考卷不空转）。
- 红线六适配（audit_neighbors）：现版包**缺眼睛清单即红**；清单缺在役眼（抹掉一个提名者让它静默缺席而配置说在役）即红；deterministic 眼现场重算对表（定排者榜 sim 逐条对＋确定提名者恰等对——语料文本被改／规则件已变即红，双跑 diff 非零亦红）；anchored 眼读录音对表（响应哈希入包而录音不在场／指纹不自洽／提名与录音不符即红；清单记缺席而包内有其提名即红）。签名面同口径：required＝stored 热集 ∪ 现算热集（现算含现役提名者的追加提名——LLM 眼后来上线会把老包的现算热集扩员，逼按新人重审，fail-closed 不静默）；自愿处置可引用机器清单（topk 榜）∪ 提名条目。
- 负例夹具（核签门 88 项内自证）：非确定设备注册为 ranker→加载即拒；提名指向不在册 fid→该眼拒用提名全数弃用；抹掉在役提名者（哈希全套重算过四查、强写人签事件）→审计红「眼睛清单缺在役眼」（签名面另被注入防线顶回）；缺 eyes 节的现版包→审计红；假响应哈希→录音不在场红；缺席而有提名→红。

## 五、AGT 验收实录（两硬标准，2026-10-24 本批实测）

自造草稿于 /tmp（AGT-13＝`record(ctx(a, t)) → cited(ctx(a, t))`＋「上下文只记引用」文本；AGT-14＝`cost(ctx(a, t)) = spent(a, t)`＋「花费按上下文复算」文本），`sih probe --draft` 实跑：

- **硬标准一（AGT-13 逼出 EVI-03 进必处置清单）**：定排者榜（eye-ngram）前十＝CTX-01 0.1830／CTX-04 0.1500／CTX-12 0.1447／CTX-16 0.1209／CTX-02 0.0987／CTX-11 0.0967／CTX-10 0.0947／CTX-15 0.0817／CTX-07 0.0810／CTX-06 0.0708——**EVI-03 不在榜内**（n-gram 榜单外）；eye-scripted-judge 追加提名 EVI-03（「同构跨域：只记引用↔状态只存引用，引用换域不换构」）；热集（必处置面）＝CTX-01／CTX-04／CTX-12（定排者前 3）∪ **EVI-03（via eye-scripted-judge，sim 0.0560）**。签核面同证：内存造 AGT-13 新增出的 D1 包，签名缺 EVI-03 处置即拒签——追加提名真起作用。眼睛清单如实：eye-ngram〔ranker·确定·free·present〕、eye-scripted-judge〔nominator·确定·free·present〕、eye-llm-judge〔nominator·锚定·premium·absent：端点不可达〕。
- **硬标准二（AGT-14 sanity）**：定排者榜首＝CTX-10（sim 0.7859，断层第一；第二 CTX-12 0.1426）——n-gram 行为不变；剧本眼亦提 CTX-10（via 两眼并记）。
- LLM 眼实录：端点 127.0.0.1:8220/v1 不可达（连接拒绝）→全程如实缺席；录音面留四份夹具证（fixture=true，剧本演员 transport 代跑 FS-1～FS-4，证「解析→提名→录音→哈希」整条通路）。端点可达时首跑即记 live 录音（fixture=false），此后同查询响应漂移即红。

## 六、限度与候办

- 本批是工具面＋政策件扩展：不动任何公式/公理/材料断言/词册/符号表正文，存量 111 条公式零指纹漂移（intake --replay-all 全对上）；runtime/law/agent-runtime.toml 只读考题未碰（AGT-13/14 是自造草稿，冻结在考题组，不入册）。
- LLM 眼真跑记录音一次＝本批未达（端点不可达）——候端点上线首跑补记；剧本规则现两条（同构跨域例），扩规则＝改数据件随裁定（冻结考题会盯住既有期望）。
- 眼睛名额候扩：分意器 v2（换装口径不变：换实现＋换规格串＋换铭牌）；cheap 档未用。眼政策的修订链首条候未来改默认时落。
- ROADMAP 记 D17（eye 批）；BACKLOG 记候办（LLM 真跑记录音、规则扩员、v2 分意器换装沿用既有条）。

来源：2026-10-24 eye 批（用户明令：眼睛插座三件首装、热集＝定排者 top-k ∪ 提名、缺席降级、冻结考题、AGT-13/14 验收、裁定随批落；签发人与日期见提交信息）。

## 七、铭牌 spec 的位置口径（2026-12-11 用户裁定，ZCode 代签）

- 改动：铭牌 `eye-scripted-judge` 的 `spec` 里「规则住 `py/eyes/fixtures/scripted-rules.toml`」改为「规则住键 `file_py_eyes_scripted_rules_toml`（位置以键表为准）」，其余文字一字未动。规则件现位 `tests/fixtures/eyes/scripted-rules.toml`，位置以键表 `core/paths.toml` 为唯一出处，铭牌不再写位置字面。
- 原因：整树搬位后旧位置字面是死串（键表已切到新位）。
- 聚合面 `core/law/device-plates.toml` 与索引 `generated/model/plate-map.tsv` 由 `sih plate-map --write` 重渲，不手改。
- 用户原话（2026-12-11）：「签字你代签，把测试登记进清单，法条先不动」。本节由 ZCode 代签。

来源：2026-12-11 用户裁定（ZCode 代签；依 RUL plate-authority §四「改牌必挂裁定」与本件同笔）。
