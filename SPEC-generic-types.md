# 泛型类型层规格（G1 完整泛型设计）

> 性质：**设计件，实施另立批**。本件不动 `py/`、`core/` 一字，只定「签名表怎么写泛型、引擎怎么读、生成物怎么变、闸怎么验」。
> 授权：用户 2026-12-03 拍板——类型层顽固缺口（`count`／`spec`／`gate`／`declared` 等）根因是**签名窄、用途宽**，一步到位做完整泛型，不做最小补丁。
> 收敛边界（写死，防扩张）：完整泛型 = **参数化种类 + 类型变量 + 合一**。**不是**依值类型、不是高阶种类（`F α` 里的 `F` 不能是变量）、不是类型类、不是子类型／公共上界。凡本件没写的类型能力，一律不做。

---

## 〇、一句话结论

**给签名表的 `type` 字段加一层显式 `∀` 绑定：`∀ α ∈ {claim, id}. α -> content`；变量在**符号级**声明、在**每个使用点**各自实例化、按闭种类的有限域合一；发射 Lean 时全册实例化唯一就特化成具体类型（生成物逐字节不变），多实例化才出 `{α : Type}`；残余变量只许 skolem 成不透明种类，不许拿变量绕过返回类型检查。**

配套一条硬口径：**10 本已真类型的书在整条迁移线上必须保持 `typed` 且逐字节不变**——这条一破即停，因为它是「引擎改动没污染既有执法面」的唯一机械证据。

### 基线（G1 写作时，2026-12-03；旧数，留档）

| 读数 | G1 写作时 |
|---|---|
| 模型书 | 14 本（真类型 10／退旧译法 4：agent-runtime、context、nameplate-registry、tide-transaction） |
| 公式级类型错误 | **54 条**（agent-runtime 24｜context 16｜nameplate 8｜tide 6） |
| `expr-gap` 登记缺口 | 12 条 |
| 泛型能直接清掉的错误 | **9 条** |
| 泛型会**新暴露**的错误 | **2 条**（LSE-06、NPL-06） |
| 迁移后翻成 `typed` 的书 | **0 本**（54→47） |

### L2 施工前复算（L1 合并点 `6d4ca233`，2026-12-04）

| 读数 | 复算值 |
|---|---|
| 模型书 | 15 本（L1 后新增 ledger；真类型 11／退旧译法 4：agent-runtime、context、nameplate-registry、tide-transaction） |
| 语义档未定公式 | **13 条**（agent-runtime 4｜context 2｜nameplate 6｜tide 1；ledger 已由 M1 补型翻 typed） |
| 降级 | **28 处** |
| 推导边／见证／签核 | 198 边红 0；见证 755/755；签核 151/151 |

### L2 施工后复算（`law/full-generic` 收口，2026-12-04）

| 读数 | 收口值 | 变化 |
|---|---|---|
| 真类型书 `typed` | **12 本**（新增 tide-transaction） | +1 |
| `typed_skolem` | 0 本（agent-runtime 整册 fallback；skolem 只出现在混合片段） | — |
| 退旧译法 | 3 本（agent-runtime、context、nameplate-registry） | −1 |
| 语义档未定公式 | **5 条**（agent-runtime 3｜context 1｜nameplate 1） | 13→5 |
| 降级 | **18 处** | 28→18 |
| 引擎/Lean 判定不一致 | 0 条 | — |
| 11 本原 typed 书生成物 | **逐字节不变**（ledger 在内） | 哈希闸 |

**归因（confounded）**：本批多符号同批落地，且 tide 翻绿是 count＋edge.all 两条合打的结果；不得把某本书翻绿归到单个符号头上。剩下 5 条不是泛型缺口：AGT-15（铭牌字段语义裁定）、AGT-19（取证来源裁定）、AGT-21（invoked 设备位残留 d 种类未定）、CTX-16 第一层（kind_of 种类对齐）、NPL-06（reg 钉法需机制裁定，本批停点）。

---

## 一、语法（Q1）

### 1.1 BNF（`type` 字段内部文法，纯增量）

```
sigtype    := [binder] arrowchain
binder     := "∀" varbind ("," varbind)* "."
varbind    := var ["∈" sortset]                    # 省 ∈ 即「全域」
sortset    := "{" sortterm ("," sortterm)* "}"     # 闭集：每个元素都是闭种类项
arrowchain := typeexpr ("->" typeexpr)*
typeexpr   := sortterm | var | "_"
sortterm   := sortname typeexpr*                   # 参数个数照 sorts.toml 的 params 现读，不猜
var        := "α"|"β"|…（**小写希腊单字母**，见 1.2）
```

### 1.2 词汇决定（为什么是希腊字母、为什么必须写 ∀）

| 决定 | 为什么 |
|---|---|
| 类型变量 = **小写希腊单字母**（α β γ δ ε ζ η θ ι κ λ μ ν ξ ο π ρ σ τ υ φ χ ψ ω） | `sorts.toml` 的名字强制 `^[a-z][a-z0-9]*$`（ASCII 小写，见 `load_sorts` 第 301 行 `SORT_NAME_RE`），希腊字母与它**零交集**；又躲开签名表里 `D`／`G`／`L`／`I`／`M` 这些拉丁论域记号（人读不会混）。 |
| 必须写 `∀ … .`，**不采用**「大写即变量」 | 大写即变量会把 `set Nat`（少写一个 `o`、或误把 Lean 内建名当种类）从「报红」变成「静默当成变量」——那是最难查的一类错。显式绑定等于**变量声明**，拼错就报「未绑定的类型变量」，fail-closed。 |
| 保留 `_` 通配 | 用户原话里的 `set _ -> count` 要能写。`_` 是**匿名变量**：每次出现各造一个新变量，等价于「用一次的 α」。零新语义，纯糖。 |
| 变量与种类名同名不可能 | 见上：ASCII 小写 vs 希腊字母。所以 `id`、`content`、`count` 这些**永远是种类**，`α` **永远是变量**，没有歧义层。 |

### 1.3 与现有写法如何共存（三条不变量）

1. **没有 `∀` 的类型串，解析结果与今日逐位相同**。`id -> content`、`set claim`、`prop` 全部走原路（`TypeParser.parse_type` 不动其语义）。这条保证「存量 569 个已定类型符号一个都不动」。
2. **`∀` 只吃掉前缀，不改变箭头段数的规则**：谓词 `type` 仍只写参数（返回固定 `Prop`），函数仍写「参数…＋返回」（`parse_sig_type` 第 384 行起的两条段数检查原样保留）。
3. **括号语义不变**：括号里仍只许单个种类项，箭头只许写最外层。

### 1.4 十二个缺口符号的写法（逐条落定，含「写不出来的那五条」）

| # | 符号 | 建议 `type` | 状态与理由 |
|---|---|---|---|
| 1 | `count` | `∀ α. set α -> count` | ✅ 可写。基数对任何元素种类都成立，**不加 bound**（加 bound 是假精确）。 |
| 2 | `spec` | `∀ α ∈ {claim, id}. α -> content` | ✅ 可写。两读正好是这两类受事，返回恒 `content`。 |
| 3 | `gate` | `∀ α ∈ {claim, content, set claim}. α -> claim` | ✅ 可写。`claim`（判读件）／`content`（铭牌规格）／`set claim`（登记册）三读；返回恒 `claim`。 |
| 4 | `declared` | `∀ α ∈ {count, content, set content, set claim, id, claim}. α` | ✅ 可写（谓词只写参数位）。六读＝计数／字段值／种类集／共享集／标识／断言。 |
| 5 | `edge.all` | `∀ α ∈ {id, set id}. α -> set id` | ✅ 可写。点读与图读都收，返回恒边集。 |
| 6 | `impls` | `∀ β ∈ {claim, id}. id -> set β` | ✅ 可写。`w` 是工作标识；元素种类随读法变（`count` 读 claim／`verifiers` 同集读 id）。β **只在返回位**出现 → 按 D6 skolem。 |
| 7 | `invoked` | `∀ α ∈ {id, content}. id -> α` | ✅ 可写。代理位恒 `id`，设备位两读。 |
| 8 | `declared_effect` | ✗ | **写不出来，且不该写**：`AGT-15` **同一条式子**里，`declared_effect(e)` 既要是 `set content`（喂 `declared`）又要是 `content`（进 `canon_tuple`／与 `plate_at` 成对相等）。泛型给的是「每次使用各选一个种类」——两处各选一个，等式两边就**不是同一个值**，类型过得去、意思已经死了。这是**数据裁定**问题（字段到底是内容还是声明集），不是类型语言问题。 |
| 9 | `declared_risk` | ✗ | 同上，与 `declared_effect` 同源。 |
| 10 | `plate_at` | ✗ | 同上：返回二元组的元素种类被同一对字段钉死，两侧必须同种类。 |
| 11 | `judged` | ✗ | `judged` 自己是 `→ count`，没缺口；缺口在**同一个 `b`** 被 `score`／`ledger_ok`（id）与 `total`（content）两向钉死。要么裁 `b` 是 `id`，要么裁 `total` 吃 `id`——是种类对齐，不是泛型。 |
| 12 | `stalled` | ✗ | 三参全放开就是 `α -> β -> γ -> prop`，**恒真**，等于没签。真冲突在体内：`k - last_progress(…)` 要 `time`，`> stall_threshold(…)` 要 `count`——是数值升降档／种类对齐问题。 |

> 7 条可写、5 条写不出来。**写不出来的五条不是本设计失败，是本设计把「哪条真能用类型解决」分出来了**——它们该退回数据裁定线，而不是硬套泛型蒙过闸。

---

## 二、变量作用域（Q2）

### 2.1 决定：**变量在符号级声明，公式级没有类型变量**

- 一个符号的 `type` 串里 `∀` 绑定的变量，作用域＝**这一行签名的整条箭头链**，不跨符号、不下到公式。
- 公式里**不出现** `∀ α.`（类型层与式子层彻底分开：`∀` 在式子里是项量词，在 `type` 字段里是种类量词，两处不同解析器，互不干扰）。
- **同一符号在同一公式里出现两次 → 两次各自实例化**（§三）。这不是「同一变量的两次出现」，所以不要求种类一致。

### 2.2 与「项变量」的边界（这条是防倒退的关键）

| 东西 | 作用域 | 种类怎么定 | 现状是否变 |
|---|---|---|---|
| **项变量**（式子里没被 ∀/∃ 束定、也不在符号表里的名字，如 `x`、`b`、`active_leases`） | 整条公式 | 一个变量、一个种类，全公式一致 | **不变**（`Inferencer.get_var` 现逻辑原样保留） |
| **类型变量**（`type` 字段里 `∀` 绑的希腊字母） | 符号级 | 每次使用点各造一套 | 新 |

> 为什么必须区分：`AGT-40` 的错（`b` 既当 id 又当 content）正是「项变量必须单种类」抓出来的。若把「每使用点实例化」也套到项变量上，这类真错会被放过——那是把闸拆了。

---

## 三、实例化时机（Q3）

### 3.1 决定：**每个使用点新建一套新鲜变量**

「使用点」＝ 一次 `call` 节点，或一次裸 `id` 节点（0 元泛型符号，若有）。

### 3.2 证据（不是口味问题，是硬需求）

`THM-01` 一条式子里同时有：

```
count(flow.all)          -- flow.all : set content
count(ebb.all)           -- ebb.all  : set content
count(edge.all(G))       -- edge.all : set id
```

- 若「全公式共享一套变量」：`α` 先被 `content` 钉住，再遇 `id` → 整条判不了 → tide 永远翻不动。
- 若「每使用点一套」：三处各拿 `α₁=content, α₂=content, α₃=id`，通过。

**结论：per-use 不是优化，是 `THM-01` 能过的前提。**

### 3.3 附带决定

1. **具体符号（签名里没有变量）零变化**：没有变量可实例化，行为逐位同今日。
2. **变量带 bound 时，实例化出来的新变量继承同一 bound**（bound 是签名的一部分，不是使用点可改的）。
3. **同一个 `id` 节点重复求值不重复实例化**：`infer` 是纯递归、无记忆，每个 AST 节点恰好走一次，所以「每使用点一次」是确定的、可复算的（不依赖遍历顺序）。

---

## 四、合一规则（Q4）

### 4.1 规则表

| 左 | 右 | 处置 | 备注 |
|---|---|---|---|
| 变量 `α` | 具体闭种类项 `T` | 若 `α` 有 bound 且 `T ∉ bound` → **错（bound 越界）**；否则 `α := T` | 先 `occurs` 检查；`T` 可以是原子种类，也可以是**闭合**构造项（如 `set claim`） |
| 变量 `α` | 变量 `β` | 并查式合并：`β := α`（或反向），**bound 取交集**（`None` 视为全域）；交集为空 → **错（域不相交）** | 合并后必须把 bound 带到代表元上，否则 bound 会「跑丢」 |
| 变量 `α` | 构造项 `set β`／`prod β γ` | 递归：`α` 只有在 bound 里含**闭合项** `set β…` 才能绑；否则按「bound 越界」处理 | 例：`α` 遇 `set claim` 是「变量 ← 闭项」，直接按第一行；`α` 不能等于 `set α`（occurs 杀） |
| `set α` | `set claim` | 头名与元数一致 → 递归合一 `α ~ claim` | 现有结构性合一的扩展点：**多一条「落到具体种类时查 bound」** |
| `set α` | `prod x y` | 头名不同 → 错 | 原样保留 |
| 具体 | 具体 | 同名同元数 → 递归；否则错 | 原样保留 |

配套保留的既有约束（不得丢）：

- `numeric` 约束（数字字面量、`+ - * / ^`、`Σ` 体）与 `ordered` 约束（`≤ ≥ < >`）继续用 `numeric_vars`／`ordered_vars` 传播（`_constrain` 第 726 行、`_require` 第 743 行）；变量合并时这两个集合必须一起搬。
- `occurs` 检查（第 696 行）原样。

### 4.2 失败降级到哪一层：**公式判不了 → 整册退旧译法**（沿用今日，不新增层）

| 层次 | 处置 | 为什么 |
|---|---|---|
| 使用点 | 抛内部异常（带分类） | 一个调用点对不上，就没法给它出 Lean 文本 |
| **公式** | 该条 `Unresolved` → 记进 `semantic_errors` | 推理粒度天然是公式（每次 `Inferencer` 一条式子） |
| **书** | 任一公式判不了 → **整册退旧译法**（`render_book_semantic` 第 1183 行起） | ①Lean 一个文件只有**一张全局符号表**：同一符号不能一半 `count : List SClaim → Nat`、另一半 `count : U → U`；②今日已立「不混排」口径（第 1160 行注释「不混排，避免半边真类型半边 U」）。**混排不是更细，是不可能。** |

### 4.3 失败分类（新增，必须逐条进报告，不许混在「降级 N 处」里）

| 类 | 触发 | 报告字段 | 语义 |
|---|---|---|---|
| `sort_clash` | 具体 vs 具体不同名／元数不符 | `semantic_errors`（原文照旧） | 今日已有的错，不是泛型引入 |
| `bound_violation` | 实例化落在 bound 外，或两 bound 交集空 | 新增 `bound_errors` 列表 | **泛型引入的新错误类**，必须单独点名，否则会被当成「又一条降级」忽略 |
| `residual` | 推理完还剩非 existential 变量 | 新增 `residual_errors` | 说明签名或数据缺一块（见 §九 B1 的 `LSE-06`） |

---

## 五、与 kinds（种类词表）的关系（Q5）

### 5.1 决定：**`sorts.toml` 一字不改，种类变量不是种类**

- **不新增 `[[sort]]` 行**：变量不是「一种东西」，是「占位的东西」。给变量立种类行会把「域」和「值」搅在一起（且 `params`／`lean` 字段对它无意义）。
- **不新增字段**：`SORT_KEYS` 闭集（`load_sorts` 第 181 行）保持 8 个键。变量域从**现有字段机械推导**：

```
变量可取值域（缺省全域） = { 闭种类项 T | T 的顶层种类满足 lean(T) ≠ "Prop" }
```

即：**16 个原子种类里除 `prop` 外的 15 个**（id、content、count、money、time、real、bool、state、verdict、ref、trace、error、claim、form、evidence）＋ **`set`／`prod` 的闭合应用**（如 `set claim`、`prod content content`）。

### 5.2 为什么排除 `prop`

`prop` 映射到 Lean 的 `Prop`，是**命题**不是值：`∀ α. set α -> count` 若允许 `α = prop`，就得到「命题的集合」，会引出一整类「把真值当内容算」的怪式子（且 `prop` 已有专门口径：只在谓词位／命题参数位，见 `sorts.toml` 第 30-34 行）。排除是**收紧**，不是省事。

### 5.3 与 `ordered`／`numeric` 的关系

- 变量本身不带 `ordered`／`numeric`；约束在**合一落定**时照旧检查（`is_numeric`／`is_ordered` 只对具体种类返回真）。
- 因此 `count` 与 `time` 都映射 `Nat`、都可 `numeric`——**Python 类型层分得清，Lean 分不清**（见 §七 F5）。

### 5.4 与「公共上界」的关系（明确不做）

`expr-gap` 的 `revisit` 里写过「公共上界（如 object）」。**本设计不做子类型、不做上界**：`gate` 的三读用**有限枚举 bound** 表达，而不是「claim／规格／登记册都是 object 的子类」。理由：上界要引入偏序与子类型合一，是本设计收敛边界的直接越界；有限枚举在闭集 18 种类上是**可穷举、可机械验**的，够用。

---

## 六、Lean 输出（Q6）

### 6.1 形态：隐式 `{α : Type}` 参数，core-only

```lean
-- 泛型签名（多实例化时）
axiom count    : {α : Type} → List α → Nat
axiom declared : {α : Type} → α → Prop
axiom impls    : {α β : Type} → α → List β
axiom gate     : {α : Type} → α → SClaim
```

- 用**隐式** `{…}`（不是 `(…)`）：调用点不必手写类型实参，与今日调用形 `(count x)` 兼容。
- `α : Type` 就够：`sorts.toml` 里每个不透明种类都声明成 `axiom SX : Type`，`List α : Type` 自洽；**不需要 `universe`、不需要 `Type u`**。
- **零 import**：只用 `Type`／`List`／`Prod`／`Prop`（全部 Lean 4 core）。`分析档`（`lean/analysis`）才碰 Mathlib，本轨不碰，`禁止 import Mathlib` 这条不破。
- `set_option autoImplicit false` 保留：所有绑定都显式写在公理类型里，不靠 Lean 猜。

**已实测**（本机 Lean 4.35.0，core-only，`autoImplicit false`）：

```lean
axiom count : {α : Type} → List α → Nat
axiom impls : {α β : Type} → α → List β
axiom S_sk_1 : Type
axiom F_AGT_27 : (@count S_sk_1 (@impls SClaim S_sk_1 w)) ≥ implMin   -- 通过
```

### 6.2 发射策略：**全册实例化唯一就特化（逐字节同今日），多实例化才多态**（D9）

| 情形 | 发射 | 调用点 | 生成物 |
|---|---|---|---|
| 本册对该符号**只有一种**实例化 `T` | 具体化：`axiom count : List SClaim → Nat` | 不变：`(count x)` | **与今日逐字节相同** |
| 本册出现**≥2 种**实例化 | 多态：`axiom count : {α : Type} → List α → Nat` | 显式：`(@count SContent (flow.all))` | 变（本册唯一） |
| 残余（existential）变量 | skolem：`axiom S_sk_1 : Type` + `@impls SId S_sk_1 w` | 显式 | 变，且**标记 `typed_skolem`** |

**为什么特化优先**（这是本设计最实用的一条）：

1. **回归闸从「看人眼」变成「看哈希」**：今日 14 册里没有任何一册对同一泛型符号用到两种元素种类（`count` 在 intent／lease／memory 都只吃 `set claim`；`gate`／`spec` 在 layer-boundary／evidence 都只吃 `SClaim`）——所以**迁移后 14 册生成物应逐字节不变**。这比「不用泛型的书不变」强得多：它证明「引擎改了，执法面一个字节没动」。
2. **生成物仍是今日的形状**：读 `generated/lean/intent.lean` 的人看到 `count : List SClaim → Nat`，不会被一屏隐式参数劝退；通用签名住在 `signature.toml`（法源）与 `generics.tsv`（账），不挤进执法面。
3. **风险最小**：多态发射只在一册真的需要时出现，出错面被压到最小。

代价与补偿：特化后的公理**是特例不是法**，所以生成文件头注必须写一行 `本册 count 特化到 claim（全册唯一实例化）；通用签名见 core/law/signature.toml`，且 `generics.tsv` 记下通用签名与每种特化——**不许让人误把特化当法**。

### 6.3 残余变量 skolem 化（D6）

- 只有**「只在返回位出现」的变量**（`impls` 的 β）在推理完仍未被约束时，才允许 skolem 成新的不透明类型常量 `S_sk_<n>`（每册内递增、确定性命名）。
- 其他任何残余（`count` 的 α 落在 `LSE-06`）**一律硬错**，不许 skolem。理由见 §七 F3：把「集合的元素种类未知」skolem 掉，等于把「在手租约是断言集」偷偷弱化成「某个未知类型的集合」——那是把意思删了还不留痕。

---

## 七、失败模式：泛型会让什么变松，各自的补偿（Q7）

| # | 会变松的地方 | 具体后果 | 补偿检查（落点） |
|---|---|---|---|
| F1 | **无界 `∀ α` 让谓词变恒真**：`declared : ∀α. α` 收任何东西 | 「已声明」这条断言退化成「随便什么东西」 | ①凡是 `expr-gap` 里登记了**≥2 条 readings** 的符号，其 `type` 若含变量**必须带 `∈ {…}` bound**——检查放进 `py/symbols.py` 的 `check_expr_gap`（只读检查，不新门）；②纯单读符号（`count`）允许无界，因为它本来就该收所有集合。 |
| F2 | **返回位裸变量**：`f : α -> β` 让调用方自选答案（用户点名要防的那条） | 式子类型全过、意思全空；`AGT-15` 式「同一值两种种类」会被蒙过 | **文法级禁令**：函数的最后一段（返回段）不得是裸变量（`α`／`_`）。要泛型就泛在参数位或构造子内部（`set β` 可以，β 是构造子参数）。`parse_sig_type` 加一条检查，载入即拒。 |
| F3 | **残余变量被 skolem 掩盖** | 一本册子「typed」了，但里面有一条式子说的是「某个未知类型」 | 残余只许**existential** skolem（D6）；`residual_errors` 单列；`typed_books` 与 `typed_skolem_books` **分两个桶**报，不许合并。 |
| F4 | **特化发射掩盖泛型** | 人以为 `count` 就是 `List SClaim → Nat` | 生成物头注写特化事实；`generics.tsv` 记录通用签名＋每册特化；`--semantic` 报告里带 `specialized` 计数。 |
| F5 | **`count`／`time` 都映射 `Nat`** | Lean 侧看不住「计数当时刻」 | Python 种类层先判（`sorts.py` 的 `is_numeric`／种类名比较）；生成文件头注记一句「本档 Lean 侧 count/time 同型，种类判别只在 Python 层」。**这是诚实的已知盲点，不是隐藏的。** |
| F6 | **同一符号两次不同实例化**曾是真好错 | 真错被当成多态放过 | 只对「签名里真有变量」的符号放开；**具体符号的合一规则一字不改**；留负例 `st_cnt(a) ⊆ st_set(b)` 必须仍被杀（§八 负例清单 N2）。 |
| F7 | **bound 被随手放宽到全域**以「让它过」 | 泛型退化成 `any` | ①bound 是**签核数据**（`signature.toml` 的 `type` 字段改动走签核链）；②`generics.tsv` 每次重渲，bound 变宽在 diff 里一目了然；③`py/symbols.py` 对「登记了双读却写全域 bound」的符号打**黄**（不红，留人看）。 |
| F8 | **变量可绑 `prop`** | 命题被当值塞进集合／算术 | 域排除 `prop`（§5.2）；负例 N3。 |
| F9 | **特化导致跨册同名异型**（intent 的 `count : List SClaim → Nat` 与 tide 的多态版） | 将来若要跨册 import 会撞车 | 今日各册独立、无 import；在 `generics.tsv` 记明；将来真要跨册，走 `--no-mono` 全多态模式（同一开关，不是新路径）。 |

---

## 八、回归闸：怎么机械证明「不该变的没变」（Q8）

### 8.1 三层判据（全自动，逐层可独立跑）

**第一层：不做泛型的书 → 逐字节不变**

```bash
# ① 从 master 取基线哈希（生成物已入仓，所以基线就是 git 里的字节）
cd /Users/moc/workspaces/SiAgent/sihankor-wt-g1-spec
mkdir -p experiments/generics
for f in generated/lean/*.lean; do
  printf '%s  %s\n' "$(git show "master:$f" | shasum -a 256 | cut -d' ' -f1)" "$f"
done > experiments/generics/baseline.sha256

# ② 重渲并取现值
env PYTHONPATH=py python3 py/lean_sketch.py --all --semantic
for f in generated/lean/*.lean; do
  printf '%s  %s\n' "$(shasum -a 256 "$f" | cut -d' ' -f1)" "$f"
done > experiments/generics/after.sha256

# ③ 对表：必须零差异（含 moc 的 14 册）
diff experiments/generics/baseline.sha256 experiments/generics/after.sha256 && echo "G1-REGRESS OK"
git diff --exit-code -- generated/lean && echo "G1-WORKTREE-CLEAN"
```

**第二层：用泛型的书 → 特化后仍逐字节不变**（同一条命令即覆盖：因为 D9 规定「全册唯一实例化就特化」，今日 14 册都落在唯一实例化一侧，所以第一层就该全绿）。只有出现「一册两种实例化」时才有差异，且必须**在白名单里点名**（今日白名单为空；`tide-transaction` 翻成 typed 后会进白名单，届时差异只许是 `count`／`edge.all` 的 α 泛化）。

**第三层：闸不空转（反例控制）**——证明这条闸真能杀：

```
在 selftest 里加一本假书，两条公式：count(st_set(a)) 与 count(st_ids)
→ 断言：生成文本里出现 "{α : Type}"，且不出现 "axiom count : List"
（即：多实例化必须走多态发射，不许被特化成任何一边）
```

### 8.2 今日闸的两个洞（必须同批补上）

1. **`--semantic` 不在门里**：`py/hooks/pre-commit` 第 28 行跑的是 `lean_sketch.py --all`（旧译法），`py/gates.py` 第 108 行同样是 `["--all"]`。**旧译法完全不看 `type` 字段**（`symbol_type` 第 170 行只读 `kind`／`arity`），所以类型层怎么改，这道门都不响。→ 本批必须把门改成 `["--all", "--semantic"]`（今日 14 册本来就全绿，加参数零风险）。
   **实测附注（本件写作时踩到）**：仓里 `generated/lean/*.lean` 存的是**语义档**产物；提交时 pre-commit 跑 `--all`（旧译法）会把 14 册**全部覆写成旧译法产物**，提交完工作区立刻变脏（我写本件时实测到 14 册全被改写，已 `git checkout -- generated/lean` 复原）。也就是说：**哈希闸必须与门用同一个档位**，否则「闸红」可能只是 hook 覆写造成的假红。把门改成 `--all --semantic` 同时修掉这个来回覆写——一步两得。
2. **符号门的边**：`py/symbols.py` 只查 `type` 非空（第 631 行附近），**不解析** `type`。→ 泛型串写坏了（如未绑定变量、返回位裸变量）只有 lean_sketch 能看到；所以 §8.1 必须跑 `--semantic`，不能只靠 `symbols`。

### 8.3 验收命令合计（批收口跑这一串）

```bash
env PYTHONPATH=py python3 py/lean_sketch.py --all --semantic   # 14 册绿，semantic=typed 10 本
env PYTHONPATH=py python3 py/symbols.py --selftest             # 含新增泛型自证
env PYTHONPATH=py python3 py/symbols.py                        # 无新红
env PYTHONPATH=py python3 py/gates.py                          # 与基线红名单逐项对表（只许少不许新）
git diff --exit-code -- generated/lean                         # 生成物零漂
```

---

## 九、迁移路径（Q9）

### 9.1 顺序总则：**先改引擎（零行为），再改数据（一次一类）**

- **引擎在前**：新语法没有任何 `type` 用到时，解析结果与今日逐位相同——所以 B0 的验收是「14 册逐字节不变」，**用哈希证明引擎改动是惰性的**。这条比任何 review 都硬。
- **数据在后**：每次只翻一小撮符号，收口读数可归因（AGENTS：跨组件同批 = confounded）。12 条缺口若一把梭，读数是 54→47，说不清是谁清的、谁暴露的。

### 9.2 分批（每批自带验收与实测读数）

**B0 引擎（`py/lean_sketch.py` 一处，不动 `core/`）**
- 文法：`∀`／`∈`／`{}`／`,`／`.`／希腊字母／`_` 进 `TYPE_TOKEN`；`TypeParser` 加 binder 段；`parse_sig_type` 加「返回位禁裸变量」。
- 数据：`TyVar` 加 `bound`（或 `Inferencer.bounds` 侧表）；`SigType` 不动结构。
- 推理：`instantiate()`（每使用点）、`unify` 查 bound、bound 交集、`numeric_vars`／`ordered_vars` 随合并搬。
- 发射：`_lean_sig` 按「唯一实例化→特化／多→隐式 `{α : Type}`」；调用点按需 `@`；existential 残余 skolem。
- 账：`generated/lean/generics.tsv`；报告分 `typed`／`typed_skolem`／`fallback` 三桶。
- 自证：负例 N1–N6（§9.4）。
- **验收：14 册逐字节不变＋全套门禁无新红。**（此时没有任何 `type` 用新语法，所以「不变」是必然的；跑它就是为了证明引擎没副作用。）

**B1 预登记（数据，零泛型）**——先修「窄签名偷偷钉住自由变量」的地方：

| 变量 | 今天靠谁钉住 | 登记成 | 为什么必须在前 |
|---|---|---|---|
| `active_leases` | `count : set claim -> count` 的**副作用** | `set claim` | 一旦 `count` 变泛型，`active_leases` 的元素种类就没人定 → `LSE-06` 新错（实测：count 单翻 → 错 54→55，lease 掉出 typed） |
| `reg` | `gate : claim -> claim` 的副作用 | `set claim` | 同上：gate 变泛型 → `NPL-06` 新错（实测：gate 单翻 → 清 NPL-12、暴露 NPL-06，净 0） |

- **验收：14 册逐字节不变**（登记后这些自由变量的种类与今天推出来的一样，所以生成物不变）。
- **配套机械审计**：本批起，每翻一个符号之前先跑一遍「钉住审计」——把该符号换成全泛型签名，重渲，凡新出现的 `residual` 错误都列出来（脚本见附录 B），**新残余必须落成数据登记，不许 skolem 吞掉**。

**B2 `count`（`∀ α. set α -> count`）**
- 影响面最大（5 本书：intent／lease／memory 现役 typed、agent-runtime／tide 未来）。
- 实测：清 0、暴露 1（`LSE-06`，B1 已修则 0）；`THM-01` 的错**从 count 移到 edge.all**（`set(id) vs content`）——这就是「修一层露一层」的真实形态。
- **验收：intent／lease／memory 仍 typed 且逐字节同**（三册都只吃 `set claim` → 特化）。

**B3 `spec` + `gate`（两符号一批，只碰 nameplate／layer-boundary／evidence）**
- 实测：`spec` 清 4（NPL-02／04／05／13）；`gate` 清 1（NPL-12）、暴露 1（NPL-06，B1 已修则 0）。nameplate 错 8→**3**（B1 已修时；未修则 4，多出的一条正是 `reg` 的残余），剩下三条已是下一层（`prov`／`catalog_immutable`／`path_stopped`）。
- **验收：layer-boundary／evidence 逐字节同**（`gate`／`spec` 都只吃 `SClaim` → 特化）；nameplate 仍 fallback（**不许假装绿**）。

**B4 `invoked` + `impls`（只碰 agent-runtime）**
- 实测：`invoked` 清 1（AGT-02）；`impls` 清 2（AGT-27／28）；`impls` 的 β 在 AGT-27 无约束 → 产生本仓**第一个 skolem**。
- **验收：agent-runtime 仍 fallback**；报告里 `typed_skolem` 桶 = 0（因为整册 fallback，skolem 只在「若 agent-runtime 全绿」时才算数）；门禁无新红。

**B5 `declared` + `edge.all`（等前置）**
- 实测各自清 0：`declared` 的四条读法在 context 里全被上游种类冲突挡住；`edge.all` 要等 tide 的 `GRA-03/06`、`TID-07` 先修。
- **建议：这两条押到「种类对齐线」出结果之后再翻**，否则翻了也读不出效果，只会让人误以为泛型没用。

**B6 五条写不出来的（declared_effect／declared_risk／plate_at／judged／stalled）**
- **不翻**。在本批末把它们在 `expr-gap.toml` 的 `revisit` 从「类型语言支持参数化种类」改写成**真原因**（字段种类裁定／数值升降档），把球踢回数据线。这一步是**删掉一条错误归因**，不是施工。

### 9.3 影响面（按实测排序，不是按字母）

| 顺位 | 符号 | 直接清错 | 新暴露 | 触及书 | 前置 |
|---|---|---|---|---|---|
| 1 | `count` | 0（+1 合打时） | 1 | intent／lease／memory／tide／agent-runtime | B1 登记 `active_leases` |
| 2 | `spec` | 4 | 0 | nameplate／layer-boundary | — |
| 3 | `gate` | 1 | 1 | nameplate／layer-boundary／evidence | B1 登记 `reg` |
| 4 | `impls` | 2 | 0 | agent-runtime | — |
| 5 | `invoked` | 1 | 0 | agent-runtime | — |
| 6 | `declared` | 0 | 0 | context／memory／agent-runtime | 种类对齐线 |
| 7 | `edge.all` | 0（+1 合打时） | 0 | tide | count ＋ tide 种类对齐 |

### 9.4 自证负例（B0 必须带，闸可杀）

| # | 式／签名 | 期望 |
|---|---|---|
| N1 | `st_cnt(a) ⊆ st_set(b)`（旧负例） | 仍判不了（具体符号行为不变） |
| N2 | `st_prop(a) = st_cnt(b)`（旧负例） | 仍判不了 |
| N3 | 泛型谓词吃一个 `prop` 实参（α 域排除 prop） | `bound_violation`，判不了 |
| N4 | `st_bad : ∀ α. α -> α`（返回位裸变量） | **载入即拒**（`SortError`） |
| N5 | `st_bad2 : set γ -> count`（γ 未在 ∀ 里绑定） | **载入即拒** |
| N6 | 一册两条：`count(st_set(a))` 与 `count(st_ids)` | 通过，且发射为多态（出现 `{α : Type}`） |
| N7 | `count(a) ≥ 0` where `a` 的元素种类无人定 | `residual` 硬错（不许 skolem） |

---

## 十、风险与回退（Q10）

### 10.1 最坏情况（按杀伤力排序）

1. **bound 写宽了，一本册子因此「变绿」**：例如把 `gate` 写成 `∀ α. α`，于是 `gate(count)` 也过——算式类型过了、意思废了，而报告上它是一条「typed」。**这是本设计最危险的单点**，因为下游会把 typed 当证据。补偿：F1＋F7（双读必带 bound、放宽在 diff 里可见、黄提示）。
2. **skolem 被当成绿**：某册带着 3 个 `S_sk_*` 报 `typed`，读者以为「全类型化」。补偿：三桶分报（F3），`typed` 桶必须 `skolem=0`。
3. **特化掩盖泛型**（F4）：有人把生成物当法源抄进文档。补偿：头注＋`generics.tsv`。
4. **引擎改了旧路径**：`render_book`（旧译法）若被顺手重构，14 册都会漂。补偿：B0 的哈希闸＋「旧译法一行不碰」的实施纪律（`render_book`／`Translator` 属零改动区）。
5. **数据翻太快，读数不可归因**（B2/B3 混批）。补偿：分批＋每批「清/暴露」表。

### 10.2 一键回退（三级，从快到慢）

| 级别 | 动作 | 恢复到的状态 | 用时 |
|---|---|---|---|
| L1 **数据回退** | 把 `signature.toml` 里带 `∀` 的 `type` 串改回具体种类（`git checkout master -- core/law/signature.toml`） | 立即回到今日行为：新引擎没有任何 `∀` 可解析 → 逐字节同今日 | 1 分钟 |
| L2 **引擎回退** | `git revert <B0 提交>`（只 `py/lean_sketch.py` 一处） | 引擎、自证、`generics.tsv` 一并消失 | 5 分钟 |
| L3 **整轨作废** | 丢弃 `law/generic-spec` 分支（本轨只产本文件，无代码） | master | 即时 |

**为什么 L1 能成立**：本设计的开关是**数据**不是代码——语法是纯增量，没有 `∀` 时解析路径与今日同构。这不是巧合，是刻意的：任何「加个全局 flag 关掉泛型」的方案都会多养一条代码路径（两路必漂），所以**不做 flag，数据即开关**。

### 10.3 本设计明确**不做**的事（写死防扩张）

- 不做依值类型（`Π x : α. …`）、不做高阶种类（变量不能当构造子用）、不做类型类／实例解析。
- 不做子类型／公共上界／隐式升降档（`count`↔`time`↔`real` 仍不互转）。
- 不做公式级类型变量、不做 rank-2。
- 不做「按实参种类自动重载」（那会把签名表变成一堆隐式分支，失去机械可读性）。
- 不动 `py/tide_poc.py`（式子解析器）、不动 `rust/` 双核（类型层只在 Python 执法面，Rust 核按 `kernel_vectors` 对表，本轨不碰）。

---

## 附录 A：引擎改动点（函数级，`py/lean_sketch.py`）

| 函数（现行位置） | 改什么 | 不改什么 |
|---|---|---|
| `TYPE_TOKEN`（186） | 加 `∀`、`∈`、`{`、`}`、`,`、`.`、`_`、希腊字母 | 其余记号 |
| `SortTable.lean`（231） | 遇 `TyVar` 时按 bound／skolem 出文本（或由发射层处理） | 具体种类渲染 |
| `TypeParser.parse_type/parse_list/parse_all`（343/366/373） | 加 `parse_binder`；`parse_type` 认 `_`／变量 | 现有括号／箭头规则 |
| `parse_sig_type`（384） | 去掉 binder 再按段数校验；**加：返回段禁裸变量** | 谓词段数／`prop` 豁免／kind 检查 |
| `load_symbol_types`（417） | 把 binder 的 bound 带进 `SigType`（新增 `binder` 字段或旁表） | 失败即拒载 |
| `Inferencer.fresh/walk/occurs/unify/_constrain`（687-741） | `fresh(kind, bound)`；unify 查 bound／交集／occurs；约束集随合并搬 | numeric／ordered 语义 |
| 新增 `Inferencer.instantiate` | 每使用点换新变量（继承 bound） | — |
| `Inferencer.infer`（781） | `call`／`id` 两处走 `instantiate` | 其余节点 |
| `Inferencer.resolve`（762） | 分「existential→skolem」与「其余→`Unresolved`」 | — |
| `Inferencer.text`（915） | 泛型调用出 `(@name T1 T2 …)`；特化时不出 `@` | 其余译法 |
| `_lean_sig`（1115） | 唯一实例化→特化；多实例化→`{α : Type} →` | 具体符号 |
| `render_book_semantic`（1158） | 收集每符号实例化集；头注写特化事实；三桶报账 | 整册退旧译法的判定 |
| `selftest_type_layer`（1333） | 加 N3–N7 负例与 N6 正例 | N1/N2 |
| `render_book`（1018）／`Translator`（433） | **零改动**（旧译法不看 `type`） | 全部 |
| `symbol_type`（170） | **零改动**（旧译法不用种类） | 全部 |

仓外联动（不在本轨，批内另列）：
- `py/gates.py` 第 108 行：`["--all"]` → `["--all", "--semantic"]`。
- `py/hooks/pre-commit` 第 28 行：同步加 `--semantic`。
- `py/symbols.py`：`check_expr_gap` 增「双读符号含变量必须带 bound」只读检查＋黄提示；不新门。

---

## 附录 B：探针复现（本件所有读数的来源）

**做法**：在内存里把 `symtypes` 换成「候选泛型签名」，用真实 `render_book_semantic` 跑 14 册，逐条比较错误集合。**零落盘、零改仓**。核心 20 行：

```python
# 只读探针（放在仓外，PYTHONPATH=py 跑）
import sys; sys.path.insert(0, 'py')
import lean_sketch as L
from lean_sketch import Ty, TyVar, SigType, PROP

def V(i): return TyVar(i)
CAND = {                                   # 候选泛型签名（本件 §1.4 的七条）
  'count':    SigType((Ty('set',(V(-1),)),), Ty('count')),
  'spec':     SigType((V(-1),), Ty('content')),
  'gate':     SigType((V(-1),), Ty('claim')),
  'declared': SigType((V(-1),), PROP),
  'edge.all': SigType((V(-1),), Ty('set',(Ty('id'),))),
  'impls':    SigType((Ty('id'),), Ty('set',(V(-2),))),
  'invoked':  SigType((Ty('id'), V(-2)), PROP),
}
# 「每使用点新变量」靠包一层 dict.get：命中候选符号时把 V(-n) 换成该 Inferencer 的 fresh()
# （脚本全文在工单附件；关键点：L.Inferencer.__init__ 里把 self 挂到全局，dict.get 用它的 counter）
```

**实测读数（2026-12-03，Lean 4.35.0，本仓 master 基底；G1 写作时探针，L1 前旧数）**

> 下表是 G1 写作时的近似探针读数，**不得当 L2 收口读数复用**。L2 正式读数见 §〇「L2 施工后复算」与 `REPORT-l2-fullgen.md`。

```
基线 54 条
count      清 0                                            暴露 1 LSE-06
spec       清 4 NPL-02,NPL-04,NPL-05,NPL-13                 暴露 0
gate       清 1 NPL-12                                      暴露 1 NPL-06
declared   清 0                                            暴露 0
edge.all   清 0                                            暴露 0
impls      清 2 AGT-27,AGT-28                               暴露 0
invoked    清 1 AGT-02                                      暴露 0
全量：清 9 暴露 2 共错 47
```

> 复算说明：探针是**近似**（它没有真 bound、没有 skolem、没有特化发射），只用于量「哪条符号挡了哪条公式」。正式读数以 B0 实施后的 `--semantic` 报告为准；两者不一致时以正式为准，并在批报里改正本表。

---

## 附录 C：决策清单（给审阅用，一条一句）

| # | 决策 | 一句话理由 |
|---|---|---|
| D1 | 显式 `∀ α ∈ {…}. ` 前缀，变量用希腊小写单字母 | 与 ASCII 种类名零交集；不搞「大写即变量」以免错拼被静默吞下 |
| D2 | 返回段禁裸变量；构造子内部可以有 | 防「调用方自选返回种类」的真空签名（用户点名的那条） |
| D3 | 每使用点实例化 | `THM-01` 一条式子要 `count` 两种元素种类，共享一套就死 |
| D4 | 项变量仍「一公式一种类」 | `AGT-40` 那类真错靠它抓，不能跟着放松 |
| D5 | 有限枚举 bound，缺省全域，交集合一，空即错 | 在闭集 18 种类上可穷举；不引入子类型 |
| D6 | 残余只许 existential skolem，其余硬错 | 免得「元素种类未知」被悄悄弱化还不留痕 |
| D7 | 公式判不了 → 整册退旧译法 | Lean 一文件一符号表，混排不可能 |
| D8 | `sorts.toml` 一字不改；域由现有字段推导 | 不给「占位」立种类行，schema 闭集不动 |
| D9 | 唯一实例化→特化发射；多实例化→`{α : Type}` | 让 14 册逐字节不变成为硬证据 |
| D10 | 不新增门；bound 检查进 `symbols` 只读面 | 复用现成设备，不另立规矩 |
| D11 | `--semantic` 进 gates 与 pre-commit | 今天类型层根本不在门里 |
| D12 | 先登记自由变量，再翻符号 | 实测 `count`／`gate` 一翻就暴露未登记变量 |

---

*本件只定规格，不含实现。实施按 §九 分批，每批以 §8.1 的哈希闸开合。*
