# 真机 Rust 核心 v1（判卷机核心移植——权威不翻，只证逐字节一致）

本件是裁定叙事的冷档；法源件只留裁定指针。本件已签发。

## 一、范围（判卷机核心＝身份计算面的移植）

- Rust v1＝判卷机核心移植，落位 `rust/sihankor-core/` 新五模块＋一对表面：
  - `src/lex.rs`——分词器：逐 token 类别与 `py/tide_poc.py` 的 tokenize 一致（别名替换 `<-> → ≤ ≥ !=` 先于分词；Unicode 运算符 ∀∃¬∧∨→⟺∈∉⊆∪∩≤≥≠；点号名字＝标识符续字符〔`edge.all`、`intent.N_max` 是单个名字〕；希腊字母区间按码点照 Python 正则；空白集＝Python re `\s` 全集含 U+001C–001F）；
  - `src/parse.rs`——递归下降解析器：与 Python 完全同一优先级与结合性（type(:) < iff(⟺) < imp(→) < or(∨) < and(∧) < cmp(=≠≤≥<>∈∉⊆) < add(+ - ∪) < mul(* / ∩ ^) < unary(¬∀∃) < atom；量词体＝最大体、绑定头可带 ∈ 域注解〔域＝atom〕；节点形与 Python 元组 AST 同构）；
  - `src/alpha.rs`——α-归一渲染与两个规范形：render／canonical（约束变量按绑定序改占位名 q0,q1,…，自由变量保名；号池整树共享、域注解用外层环境渲染且逐绑定交错推进号池——AX-ALPHA.lean 的精确口径）＋canon_free（自由变量按首现序改 qfv0、qfv1…，占位名避让式内全部名字、撞车续撇号——qfv 避让规则照 Python）；
  - `src/identity.rs`——身份派生：content_parts（`canon|ctx_version|排序后上游身份`，分隔符 "|"）／derive_identity（si:＋sha16，退人档＝human:＋fact_id）／ctx_version（sha16 对排序后公理版本表的 "|" 拼接）／公理版本（sha16(canon or statement)）＋全册重算（重名／悬空上游／成环三拒载与 Python 加载器同口径）——AX-HASH.lean 的编码链口径；
  - `src/boundary/law_in.rs`＋`src/boundary/json_in.rs`——进界面（模型书与公理册 TOML 读入；向量件 JSON 读入，手写零外部 crate）；
  - `src/bin/kernel-parity.rs`——命令面：读全部模型书＋公理册，重算全部公式身份（含档位）与公理版本，产出 `generated/model/rust-identities.tsv`（identities.tsv 同格式，带源哈希出 stdout JSON）。
- **不移植**：入库通道／门禁／誊写员等工具面（py/intake.py、signoff.py、transcriber.py 等）；**不扩语法**（语法扩展准入＝有真货需要才扩，见 §四预立纪律）。

## 二、权威不翻：口径与翻权条件

- **身份计算的权威仍是 Python 法源侧（py/tide_poc.py）**；v1 只证明 Rust 面逐字节一致，不声明 Rust 为第二权威、更不接管。
- 对表纪律（执法面已写死在 py/kernel_check.py）：**Rust 若算出任何不一致，先假定 Rust 错**——对照 Python 修 Rust；排查后若确认是 Python 实现与 Lean 证书规格不符，不改 Python 法源逻辑，如实单列「发现的分歧」交裁。本批零分歧（见 §五）。
- 翻权条件（候另一裁定，本批不动权）：翻权＝把身份计算权威从 Python 移到 Rust，须同时满足——①第十七道门连续多批全绿；②向量面随批扩（新公式进册即进向量）；③有真实需求（如 Python 侧退役或性能瓶颈）；④走裁定通道人签。缺一不翻。

## 三、验收＝第十七道「内核对表」门（py/kernel_check.py --check）

四查全绿（2026-10-24 首跑）：
- 构建＋重算：cargo build --release 绿；kernel-parity 读六本模型书＋九件公理册（core/mathematical-model/*.toml＋core/law/axioms/*.toml，双源同一份数据文件、Rust 零私设规则），重算 **95 条公式身份逐行逐字节与 identities.tsv 一致（diff 零差）**；两跑字节同（确定性）。
- 向量面（cargo test 全绿，51 例＝lib 42〔含 v1 新 22〕＋tests/kernel_parity.rs 7＋tests/parity.rs 2）：向量件 generated/model/kernel-vectors.json 由 Python 实跑产出（py/kernel_vectors.py，不改 tide_poc 一字）——95 条公式 expression→tier/canon/canon_free/content_parts 原串/identity；9 条公理 statement→version（附双规范形）；**ctx_version 对九公理全部 512 组子集（含空集）正逆双喂**（sorted 吸收顺序的实证面）；退人档 3 例（unsupported 档、无 canon、身份＝human: 前缀）＋公理版本退人半边 2 例（sha16 吃原文）。
- 新鲜度：盘上 rust-identities.tsv 与重跑一致；kernel-vectors.json 重产逐字节一致。
- 负例双证（闸可杀，不是自证）：①Rust 漂移注入（占位名 q→Q）→门红三路（67 行身份对不上＋盘上不新鲜＋cargo test 3 败——alpha 单元测试先抓）；②向量件篡改（canon 加一空格）→kernel_vectors --check 红不新鲜。注入后即还原复验归零。
- gates 注册：第十七道「内核对表」门（真机对表门之后、提交门之前）；v0 的第十五道真机对表门不动，两道并存。

## 四、语法扩展双侧同批纪律（预立，本批零语法改动）

- 判卷机语法（token 类别／优先级／结合性／渲染口径）将来扩展时，**Python 与 Rust 必须同批同步改**：法源侧改 py/tide_poc.py 的同批，rust/sihankor-core 的 lex/parse/alpha/identity 同批跟上，向量件（kernel-vectors.json）与 kernel-parity 对表面同批更新，第十七道门当批必须绿。
- 单侧扩即红：只扩 Python 不扩 Rust→向量面与身份对表红；只扩 Rust 不扩 Python→Rust 面语法超出法源＝私设规则红（红线：零私设）。
- 语法扩展准入门槛不因 v1 降低：有真货需要才扩（ROADMAP 阶段四第 2 条口径），扩什么先过裁定。

## 五、发现的分歧

本批零分歧：Rust 逐字节复刻未发现 Python 实现与 Lean 证书规格（AX-ALPHA.lean／AX-HASH.lean 及其 -CHECK.md）不符之处——95 条身份、512 组 ctx_version、双规范形全部对上。已声明的复刻边界（见 §六）不是分歧，是边界。

## 六、限度（如实报，不夸口）

- 复刻边界一处：Python `\d` 还认 Unicode Nd 数字（如阿拉伯-印度数字），Rust 面遇非 ASCII 数字字符报错不猜（语料零非 ASCII 数字；同 v0 浮点指数域不复刻的「报错不猜」口径，是已声明的边界不是数据规则）。其余词法／语法／渲染／身份面零简化。
- 权威不翻：Rust 面身份不进任何注册／入库／潮汐流（那些面权威＝Python）；kernel-parity 只是重算对照件，不是执法者。
- 对表靶是法源侧语料（95 条公式＋9 条公理＋512 组公理组合＋退人例），不是全部可能表达式：向量外输入面靠结构同构（逐层逐方法照 Python 移植＋单元测试钉口径）保证；若向量外输入双侧结果不一，走 §二「先假定 Rust 错」通道。
- 入库通道／门禁／誊写员等工具面不在 Rust（同 §一）；意图层语法扩展候真机需求（ROADMAP 阶段四第 2 条）。

来源：2026-10-24 阶段四 v1（ROADMAP §阶段四、决策 D10；法源链＝RUL rust-core-v0（防腐层与复刻纪律承前）＋AX-ALPHA.lean／AX-HASH.lean 及其 -CHECK.md（移植规格）＋py/tide_poc.py（权威参考实现）；对表执法面 py/kernel_check.py；向量面 py/kernel_vectors.py＋rust/sihankor-core/tests/kernel_parity.rs；签发人与日期见提交信息）。
