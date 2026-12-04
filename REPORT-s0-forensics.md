# S0 两义取证报告（worktree：sihankor-wt-s0-forensics／分支：law/polysemy-forensics／基底：master）

范围：只取证，不改法源、不改代码、不跑全量 gates、不签核、不 merge。
本件是**只读盘查**的产物：全部证据来自 `core/mathematical-model/*.toml` 的 `expression` 原文、
`core/law/signature.toml` 的符号行、`py/witness/` 夹具的赋值旁证，以及 `py/lean_sketch.py`
的类型语言实现（只读引用）。工作树除本报告外零改动（§六）。

## 〇、结论先行（给不看细节的人）

| 口径 | 条数 | 是哪几条 |
|---|---|---|
| **真正可拆**（真两读＋元数不一致） | **5** | `derived`、`recompute`、`turn`、`plate`、`rec` |
| **应划掉**（已无双读） | **2** | `effect`、`shared` |
| **需另裁**（引擎能力缺口，拆名解决不了） | **3** | `ebb.record`、`declared`、`gate` |
| 纯「读法都通但难定」 | **0** | — |

一句话：**旧清单 10 条里，5 条现在拆得动，2 条已经过期该划掉，3 条不是「一词两义」而是
「类型语言表达不了」——硬拆名会把一个意思拆成两个。** 另外 `divisible` 不成条：它只出现在
CTX-24 一处、只有一种读法（整除，被除数＝轮次），冲突全在 `turn` 身上，随 `turn` 条目处理。

## 一、取证口径（可复算）

1. **原文为准**：两义判定只看 `core/mathematical-model/*.toml` 的 `expression` 里该符号出现的
   **语法位置与承担的东西**（谓词位／取值位、返回什么、几元返回）；夹具赋值只作旁证。
   原因：见证求值器是无类型值空间，同一符号在不同 case 里可以被赋成 bool／数／字符串而都「跑绿」，
   夹具能证明「两读都出现过」，不能单独证明「类型纪律下成立」。
2. **排除三类同名不同物**（否则爆炸半径会虚高）：
   - 字段名 `derived_from`（不是符号 `derived`）；
   - 带前缀的另一个符号：`disp.derived`（roundtrip-closure.toml:94）、
     `intent.hyp.open.rec` / `.kappa.rec` / `.trans.rec`（intent.toml:172-186）、
     `declared_unknown` / `declared_slot` / `declared_effect` / `declared_risk`（下划线变体，各自是独立符号）；
   - 字符串值：`disposition = "derived"`（`py/witness/RT-12.toml`、`core/mathematical-model/_material/claims.toml`）、
     `t = "turn-7"`（`py/witness/AGT-14.toml`）。
3. **五选一**的定义按任务书；另加一条判定顺序（本报告用）：先看**返回什么**（Prop／值／元组），
   再看**返回元数**，最后才看**实参种类**。只有前两者不同才算「两义」；仅实参种类不同（同一关系套
   不同种类宿主）归「引擎能力缺口」，因为拆名只会把一个关系拆成两个名字，语义没分家。

## 二、10 行总表

| 符号 | 定性 | 证据（fact_id＋原文） | 拆法建议 | 爆炸半径（模型书／夹具） |
|---|---|---|---|---|
| `ebb.record` | **引擎能力缺口** | TID-04 `ebb.record(u, p, consumed(u), accept(u)) ∈ L`；TID-10 同形。两处同元数，第 4 参 `accept(u)` 是命题（`accept` 是 TID-09 定义的谓词） | 不拆名。要么补引擎（允许 Prop 作实参／加 prop 种类），要么改式形（第 4 参换显式布尔值）——两条都要裁定 | 模型 1 书（tide-transaction）；夹具 5 件 |
| `derived` | **真两读** | GRA-13 `derived(g, v) ⟺ g ≠ v`（谓词位）；THM-03 `stale.value = derived(gloss, version)`（取值位） | `derived`＝谓词（版本不等）；新名 `derived_value`＝取值（由 gloss/version 派生的陈旧值，供 THM-03） | 模型 1 书；夹具 6 件 |
| `recompute` | **真两读** | THM-01 `recompute(u) ≤ 1`（要计数）；TID-12 `hash(recompute(u)) = hash(out(u))`（要内容） | `recompute`＝重算结果（content，供 TID-12）；新名 `recompute_count`＝重算次数（count，供 THM-01） | 模型 1 书；夹具 5 件 |
| `turn` | **真两读** | AGT-04 `turn(a, t) → registered(...)`（命题位）；CTX-24 `divisible(turn(a, t), N)`（计数位）。`divisible` 只此一处，无独立两义，随 `turn` 一起动 | `turn`＝谓词（该轮发生）；新名 `turn_no`＝轮次计数（供 CTX-24，`divisible(turn_no(a,t), N)`） | 模型 2 书；夹具 4 件 |
| `declared` | **引擎能力缺口** | CTX-14 `declared(budget(a))`（计数）；CTX-13 `declared(shared(a,b))`、MEM-10 `declared(forms)`（集合）；CTX-15/22 `declared(kind_of(s))`、AGT-15 `declared(declared_effect(e))`（内容）。同一「已显式声明」谓词，实参三到四种种类 | 不拆名（补参数多态谓词）。若判读坚持分型，只能按「标量／集合」拆 `declared`／`declared_set`——是权宜，不是语义两义 | 模型 3 书；夹具 9 件 |
| `shared` | **已无双读** | CTX-07 `ctx(b, t) ⊆ (ctx(a, t) ∪ shared(a, b))`（集合）；CTX-13 `declared(shared(a, b))`——`declared` 的签名 `type` 就是 `set content`，仍是集合 | **不拆，清单划掉**。T5 的「CTX-13 又要 content」是把 `set content` 读成了 `content`（§四-2） | 模型 1 书；夹具 3 件 |
| `gate` | **引擎能力缺口** | EVI-04 `ev(refs(gate(c)), gate(c)) = pass`、ONT-17 `gate(c) ≠ none`、NPL-12 `gate(s) ≠ none`、NPL-06 `dedup = gate(reg) ∧ …`——返回都是**门对象**（取值位），实参三种（组件 claim／规格 spec／登记册 Registry） | 不拆名（补参数多态或统一宿主种类）。若要动只能按宿主拆三，超出「两义＝两拆」范围 | 模型 3 书；夹具 7 件 |
| `plate` | **真两读** | NPL-01 `plate(i) = (sig(i), spec(i), prov(i))`（三元组取值）；ONT-27 `plate(k) → impl(k)`（命题位） | `plate`＝三格取值（NPL-01）；新名 `has_plate`＝谓词（ONT-27）。签名 `kind=predicate` 与 `defined_in=NPL-01` 须一并订正 | 模型 2 书；夹具 4 件 |
| `effect` | **已无双读** | AGT-10 `effect(d) ∧ invoked(a, d) → …`、ONT-08 `effect(i) → sig(i)=(nil,Raw)`、ONT-12 `effect(i) ⟺ In(i)=nil`——全是谓词位；集合读法已由 P5-E 拆成 `effects`（AGT-42/44） | **不拆，清单划掉**。残留的实参 `id`（ONT）vs `content`（AGT 经 `registered`）是 `registered` 的类型债，不属 `effect` | 模型 2 书；夹具 6 件（AGT-42 只有过时注释） |
| `rec` | **元数不一致** | AGT-03 `rec(e) = (a, d)`、AGT-15 同（二元组）；AGT-20 `rec(e) = (b, c, output(b))`（三元组） | `rec`＝二元（代理,设备）；新名 `wo.rec`＝三元（批次,命令,输出，与 `wo.failed` 同族） | 模型 1 书；夹具 7 件 |

## 三、逐条证据（签名行＋公式原文＋夹具旁证）

### 3.1 `ebb.record`
- **签名**（signature.toml:1551）：`kind = "function"`、`arity = 4`、`type = ""`、`term = "receipt"`。
- **公式**：
  - TID-04（tide-transaction.toml:107）`ebb.record(u, p, consumed(u), accept(u)) ∈ L`
  - TID-10（tide-transaction.toml:152）`… → ebb.record(u, p, consumed(u), accept(u)) ∈ L`
  两处**逐字同形**：4 元，第 3 参是取到的内容，第 4 参是 `accept(u)`。
- **第 4 参是命题**：`accept` 是谓词（TID-09 `accept(e) ⟺ hash(consumed(e)) = hash(out(e))`，
  signature.toml:249 `kind=predicate`）。
- **夹具旁证**：`py/witness/comp.toml:262`、`tide-transaction.toml:264` 都写 `args = ["u1", "p1", "v1", "true"]`——
  第 4 参传的是布尔真值。
- **为什么是引擎缺口**：`parse_sig_type` 只接受 `sorts.toml` 注册的种类（`py/lean_sketch.py:378-398`），
  类型串里 `Prop` 只能作谓词的**返回**，不能作函数**实参**（`TypeParser.parse_type` 查 `sorts.get(tok)`，
  未登记即拒，`py/lean_sketch.py:341-358`）。所以「回执第 4 位收一个命题」在这套类型语言里写不出来，
  不是同一个名字有两个意思。
- **爆炸半径**：模型书 1（`tide-transaction.toml`）；夹具 5：`py/witness/tide-transaction.toml`、
  `py/witness/comp.toml`、`py/witness/book-model/tide-transaction.toml`、
  `py/witness/book-model/anchor-algebra.toml`、`py/witness/book-model/evolution-control.toml`。

### 3.2 `derived`
- **签名**（1386）：`kind = "function"`、`arity = 2`、`type = ""`；note 自相矛盾：「GRA-13 定义：版本不等即陈旧；
  只服务 THM-03 的 derived(gloss, version)」——它明明也出现在 GRA-13 自己的左式。
- **公式**：
  - GRA-13（tide-transaction.toml:282）`derived(g, v) ⟺ g ≠ v` —— 左式定义，返回命题。
  - THM-03（tide-transaction.toml:200）`¬closed.test(x) → hash(L1) = hash(L0) ∧ stale.value = derived(gloss, version)`
    —— 等号右侧，`stale.value` 是值，`derived(...)` 必须是值。
- **夹具旁证（两读都出现过）**：`py/witness/tide-transaction.toml:559` `derived("g1","v1") = "st1"` 且
  `"stale.value" = "st1"`（取值读法）；`py/witness/book-model/tide-transaction.toml:141`
  `derived("g1","v1") = true`（谓词读法）。同一符号在同一本模型的两个 case 里被赋成字符串和布尔——
  正是「无类型值空间下勉强共存、类型纪律下必炸」。
- **定性理由**：实参相同（gloss, version），**返回种类不同**（Prop vs content）——教科书式真两读。
- **爆炸半径**：模型书 1；夹具 6：`py/witness/tide-transaction.toml`、`comp.toml`、
  `book-model/{tide-transaction, roundtrip-closure, anchor-algebra, evolution-control}.toml`。
  （`RT-12.toml`、`_material/claims.toml` 的 `"derived"` 是 disposition 的取值，不是本符号。）

### 3.3 `recompute`
- **签名**（3294）：`kind = "function"`、`arity = 1`、`type = ""`；note「项位被套用，按函数记；
  无左侧出现位（原始符号，定义候裁）」。签名没记它在两个公式里返回两种东西。
- **公式**：
  - THM-01（182）`… ∧ recompute(u) ≤ 1` —— 与数字 1 比大小，必须是**有序计数**（「最多重算一次」）。
  - TID-12（168）`pass_all(x) ⟺ ∀ u . … → hash(recompute(u)) = hash(out(u))` —— 作为 `hash` 的实参，
    必须是**内容**（重算出来的结果）。
- **夹具旁证**：`py/witness/tide-transaction.toml:889` `recompute("u1") = 1`（计数读法）；
  `py/witness/book-model/tide-transaction.toml:314/355` 用 `hash(0)`、`hash(1)` 让「重算结果」当内容被哈希
  （取值读法）。
- **定性理由**：实参相同（u），返回种类不同（count vs content）——真两读。
- **爆炸半径**：模型书 1；夹具 5：`py/witness/tide-transaction.toml`、`comp.toml`、
  `book-model/{tide-transaction, evolution-control, anchor-algebra}.toml`。

### 3.4 `turn`（并入 `divisible`）
- **签名**：`turn`（3987）`kind = "predicate"`、`arity = 2`、`type = ""`；
  `divisible`（1496）`kind = "predicate"`、`arity = 2`、`type = ""`，note 明写「轮次合节律即 turn(a,t) 被 N 整除」。
- **公式**：
  - AGT-04（agent-runtime.toml:28）`turn(a, t) → registered(ctx_version(a, t))` —— 箭头左侧，命题位。
  - CTX-24（context.toml:197）`size(cold_face(a, t)) > 0 ∧ divisible(turn(a, t), N) → checkpoint(a, t)`
    —— `divisible` 的第 1 参，必须是**计数**（被除数）。
- **夹具旁证**：`py/witness/AGT-04.toml:12-14` `turn("a1","t1") = true`；
  `py/witness/CTX-24.toml:25-27` `turn("a1","t1") = 6`（且 `divisible(6, 3) = true`）。
  同一符号一处布尔、一处轮次号。
- **`divisible` 为什么不成条**：它只在 CTX-24 出现一次（context.toml:197），只有「整除」一种读法；
  它的两义是**被除数位置继承了 `turn` 的两义**。`turn` 拆开后 `divisible(turn_no(a,t), N)` 即单义。
- **爆炸半径**：模型书 2（agent-runtime、context）；夹具 4：`py/witness/AGT-04.toml`、`CTX-24.toml`、
  `book-model/{agent-runtime, context}.toml`。（`AGT-14.toml` 的 `"turn-7"` 是字符串值，排除。）

### 3.5 `declared`
- **签名**（1287）：`kind = "predicate"`、`arity = 1`、`type = "set content"`、`status = "stable"`。
  P5-E 已把它与 `registered`（名册在册）分名；本符号只剩「数据件里显式声明」一义。
- **公式（同一谓词，四种实参）**：
  - 计数：CTX-14（104）`ctx_tokens(ctx(a, t)) ≤ budget(a) ∧ declared(budget(a))`
  - 集合：CTX-13（97）`handoff(a, b, t) → declared(shared(a, b))`；
    MEM-10（memory.toml:106）`lesson(s) → (form_of(s) ∈ forms ∧ declared(forms))`
  - 内容：CTX-15（111）`declared(kind_of(s))`；CTX-22（167）同；
    AGT-15（109）`declared(declared_effect(e)) ∧ declared(declared_risk(e))`
- **夹具旁证（同一本模型里三种实参同时为真）**：`py/witness/book-model/context.toml:67/72/77`
  `declared(100) = true`、`declared([]) = true`、`declared("k1") = true`；
  `py/witness/CTX-14.toml:24` `declared(10)`；`py/witness/MEM-10.toml:20` `declared(["rule","skill"])`。
- **为什么是引擎缺口**：三种实参都是「已被声明」这同一个断言，没有第二个意思；缺的只是
  「谓词对任意种类多态」的写法（`type` 只能填一串具体种类，`set content` 一旦填死就判死另外两类）。
  按任务书，这正是「两读都对、类型语言表达不了」。
- **爆炸半径**：模型书 3（agent-runtime、context、memory）；夹具 9：`AGT-15`、`CTX-13`、`CTX-14`、
  `CTX-15`、`CTX-22`、`MEM-10`、`book-model/{agent-runtime, context, memory}.toml`。

### 3.6 `shared`
- **签名**（3580）：`kind = "function"`、`arity = 2`、`type = ""`；note「父代理显式共享给子代理的**小节集合**」。
- **公式**：
  - CTX-07（context.toml:54）`handoff(a, b, t) → ctx(b, t) ⊆ (ctx(a, t) ∪ shared(a, b))` —— 与上下文集合求并，
    是集合。
  - CTX-13（97）`declared(shared(a, b))` —— `declared` 的签名是 `set content`（一个集合作实参），
    所以这里仍是集合。
- **夹具旁证**：`CTX-07.toml:25-27` `shared("a1","b1") = ["s3"]`（列表）；`book-model/context.toml:230-232` 同为列表。
  `CTX-13.toml:17-19` 把它写成字符串 `"sh1"`——那是无类型求值器的写法，不代表公式侧要 `content`。
- **结论**：两条公式都读集合，`declared` 的类型也正好收集合——**没有第二读**。T5 当年把它列进来，
  是因为把 `declared` 的 `set content` 读成了 `content`（连带把 CTX-07 也说成「要 declared 吃集合」，
  而 CTX-07 根本不含 `declared`）。
- **爆炸半径**：模型书 1（context）；夹具 3：`CTX-07`、`CTX-13`、`book-model/context.toml`。

### 3.7 `gate`
- **签名**（1796）：`kind = "function"`、`arity = 1`、`type = "claim -> claim"`、`status = "stable"`。
- **公式（返回全是门对象，取值位）**：
  - EVI-04（evidence.toml:44）`passed(c) → ev(refs(gate(c)), gate(c)) = pass`（`ev` 的第 2 参是断言）
  - ONT-17（layer-boundary.toml:120）`accepts(c) ⟺ gate(c) ≠ none`
  - ONT-23（165）`passed(c) → verdict(gate(c)) = pass`
  - NPL-12（nameplate-registry.toml:94）`auto(s) ⟺ parseable(s) ∧ gate(s) ≠ none`
  - NPL-06（48）`dedup = gate(reg) ∧ audit.run(tide.process)`
- **关键订正**：T5 说 NPL-06 是「命题位」。夹具推翻了这个读法——
  `py/witness/nameplate-registry.toml:243-249` 明确写 `dedup = "g1"`、`gate("reg") = "g1"`：
  `dedup` 被赋成**门对象**，`gate(reg)` 是取值，不是布尔。
- **真正的差在实参**：`c` 是组件（claim）、`s` 是规格（spec）、`reg` 是登记册（Registry）——
  同一个「某物所挂的门」关系套在三类宿主上。按本报告口径，这不是谓词／取值两读，
  而是参数多态缺口（拆两名也治不了三种宿主）。
- **爆炸半径**：模型书 3（evidence、layer-boundary、nameplate-registry）；夹具 7：`EVI-04`、`ONT-23`、
  `comp.toml`、`nameplate-registry.toml`、`book-model/{evidence, layer-boundary, nameplate-registry}.toml`。

### 3.8 `plate`
- **签名**（3096）：`kind = "predicate"`、`arity = 1`、`type = "id"`、`defined_in = "NPL-01"`，
  note 却写「项位被套用，按函数记」——**签名自相矛盾**：kind 说谓词、note 说函数、defined_in 指向
  一个把它当元组用的公式。这是 T5 把 kind 归一成 predicate 时留下的疤。
- **公式**：
  - NPL-01（nameplate-registry.toml:12）`plate(i) = (sig(i), spec(i), prov(i))` —— 等号左侧，三元组取值。
  - ONT-27（layer-boundary.toml:195）`plate(k) → impl(k)` —— 箭头左侧，命题位。
- **夹具旁证（同一个名字两种值型）**：`py/witness/book-model/nameplate-registry.toml:54-56`
  `plate("i1") = [["f1","f2"], "sp1", "pr1"]`（三元组）；`py/witness/ONT-27.toml:11-13`
  `plate("k1") = true`（谓词）；`py/witness/book-model/layer-boundary.toml:285-287` `plate("k1") = false`。
- **爆炸半径**：模型书 2（layer-boundary、nameplate-registry）；夹具 4：`ONT-27.toml`、
  `nameplate-registry.toml`、`book-model/{layer-boundary, nameplate-registry}.toml`。

### 3.9 `effect`
- **签名**（1584）：`kind = "predicate"`、`arity = 1`、`type = "id"`；note 已记 P5-E 拆名：
  「原名保留『有无副作用』布尔读法（AGT-10、ONT-08/12）；决策效果集读法另立 `effects`」。
- **公式（全谓词位）**：
  - AGT-10（agent-runtime.toml:64）`effect(d) ∧ invoked(a, d) → ∃ s . signed(s, d)`
  - ONT-08（layer-boundary.toml:66）`effect(i) → sig(i) = (nil, Raw)`
  - ONT-12（99）`effect(i) ⟺ In(i) = nil`
  集合读法已不在本符号：AGT-42/44 现在写 `effects(d1) ≠ effects(d2)`、`effects(d1) ⊆ effects(d2)`。
- **残留说明（诚实点名）**：AGT-10 的 `d` 经 `registered(d)`（signature.toml:3388，P5-E 定成 `content`）
  会被推成 content，而 ONT 的 `i` 是设备 id——所以若逐符号填类型，`effect` 会撞 `id` vs `content`。
  但这是 `registered` 把「章程文本（content）」与「设备名（id）」并成一种类型造成的债，
  不是 `effect` 有两个意思。拆 `effect` 治不了它；该记在 `registered` 账上。
- **爆炸半径**：模型书 2（agent-runtime、layer-boundary）；夹具 6：`AGT-10.toml`、`comp.toml`、
  `layer-boundary.toml`、`book-model/{agent-runtime, layer-boundary, tide-transaction}.toml`。
  （`AGT-42.toml` 只剩过时注释里的 `effect`，实际函数键已是 `effects`；`book-model/agent-runtime.toml:10-13`
  的「已知法源缺陷」段也还是拆名前的旧话——是夹具注释陈旧，不是法源未拆。）

### 3.10 `rec`
- **签名**（3283）：`kind = "function"`、`arity = 1`、`type = ""`；note 只写「账本事件 e 的记录内容
  （代理, 设备）」——只记了二元读法。
- **公式**：
  - AGT-03（agent-runtime.toml:101）`invoked(a, d) → ∃ e . e ∈ L ∧ rec(e) = (a, d)`
  - AGT-15（109）`… ∧ rec(x) = (a, d) ∧ sealed(x)`
  - AGT-20（146）`wo.failed(b) → ∃ e . e ∈ ledger_refs(L) ∧ rec(e) = (b, c, output(b))`
- **夹具旁证**：`py/witness/AGT-03.toml:23-25` `rec("e1") = ["a1","d1"]`（二元）；
  `py/witness/AGT-20.toml:23-25` `rec("e1") = ["b1","c1","out1"]`（三元）；
  `book-model/memory.toml:519-521` 同三元；`book-model/{context, lease}.toml` 同二元。
- **定性理由**：同一函数、同一入参形状，**返回元数不同**（2 vs 3）——按任务书归「元数不一致」。
- **爆炸半径**：模型书 1（agent-runtime）；夹具 7：`AGT-03`、`AGT-15`、`AGT-20`、
  `book-model/{agent-runtime, context, lease, memory}.toml`。（`INT-23/24/25` 的 `intent.hyp.*.rec` 是别的符号。）

## 四、与 `REPORT-t5-types.md` 的三处订正（为什么旧清单会过期）

1. **`effect`**：T5 列它时是「AGT-10 布尔 vs AGT-42/44 集合」。P5-E 已把集合侧拆成 `effects`，
   现行公式里 `effect` 只剩谓词读法 → 应划掉。T5 之后没人回头删这条，所以清单显得「没冲突也硬拆」。
2. **`shared`**：T5 写「CTX-13 经 declared 又要 content」。核对签名：`declared` 的 `type` 是
   `set content`（不是 `content`），`shared` 在 CTX-07 与 CTX-13 都是集合 → 应划掉。
   附带一处小误：T5 说「CTX-07／13 又要它（declared）吃集合」，但 CTX-07 里没有 `declared`。
3. **`gate`**：T5 写「NPL-06 是命题位 → gate 两读」。夹具写得很死：`dedup = "g1"`、`gate("reg") = "g1"`，
   NPL-06 是取值位；gate 的差异在实参宿主（claim／spec／Registry），不是谓词／取值 → 改判引擎缺口，
   不是「拆两名」能解的。

## 五、下一步建议（分流，不在本轨执行）

1. **可拆 5 条**建议并成一条「拆名批」：`derived`／`recompute`／`turn`(+`divisible`)／`plate`／`rec`。
   这五条都是**返回种类或返回元数**不同，拆完模型式形只动一处（THM-03、THM-01、CTX-24、NPL-01/ONT-27、AGT-20），
   爆炸半径集中在 5 本模型书＋约 20 件夹具，可控。
2. **划掉 2 条**（`effect`、`shared`）：从待拆清单移除；`effect` 的 `id`/`content` 残留转记
   `registered` 的类型债（`symbol-map.toml` 或候办账），避免下次又被当成两义。
3. **另裁 3 条**（`ebb.record`、`declared`、`gate`）：需要用户裁定「补类型语言」还是「改式形」——
   前者动 `py/lean_sketch.py`＋`sorts.toml`（跨工具轨），后者动模型书（跨法源轨）。
   在裁定前，这三条**不应**按两义拆名。

## 六、本批零改动声明

- 只新增本文件；`git status --short` 应只显示 `?? REPORT-s0-forensics.md`。
- 未改任何 `core/**`、`py/**`、`generated/**`；未跑 gates、未签核、未 merge。
- 取证过程中未调用会写盘的生成器（`lean_sketch` 仅只读引用其类型语言实现，未执行 `--write` 路径）。
