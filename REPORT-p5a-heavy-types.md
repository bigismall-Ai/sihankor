# P5-A 重债书类型化施工报告（worktree：sihankor-wt-p5a-heavytypes／分支：law/p5a-heavy-types／基底：integ/p0-p6）

## 结论先行（给不看细节的人）

1. **降级数 109 → 68**（砍 41 处；目标 ≤60，**差 8 没达标**）。
2. **三本重债书里只有 intent 清零**（32 → 0，真 Lean 类型，概率用有理数 `Rat` 算）。
3. **agent-runtime／context 一处没降——不是类型没填够，而是条文一词多义：同一个名字在册里当两种东西用。**
   两本的撞名逐条列在 §三（每处都带探针原文与出现公式）。
4. 顺手清零两本小书：evolution-control（8→0）、roundtrip-closure（1→0）。真类型书 6 本、已定类型符号 155。
5. 按用户裁定，**扩能那一笔不撤**，但已改造成"真运算＋负例自证＋边界写清"（§一）。
   `Σ`／`∪`／有界量词／`∈`／`⊆` 都译成 Lean 核心可定义运算，**没有一个是新的无约束桩**；`∩` 做不成真运算（缺可判等实例）→ 本轨不接、不冒充。
6. **撞名拆分提案 12 条已交**（§四，P5-B 的输入），逐条标了「机械可分」还是「要判读裁量」。

---

## 一、做了什么

### 1) 引擎：语义档的真运算（改 `py/lean_sketch.py`）

| 构造 | 译法 | 真运算还是桩 |
|---|---|---|
| `∈`／`∉` | `x ∈ l`／`¬ (x ∈ l)`（Lean 核心 `List.Mem`） | **真运算** |
| `⊆` | 展开成 ∀-包含：`∀ z : α, z ∈ a → z ∈ b`（先前的 `SubsetL` 公理已删） | **真运算** |
| `Σ x ∈ S . e` | `List.foldr (fun x acc => e + acc) 0 S`（先前的 `SumL` 公理已删） | **真运算** |
| `A ∪ B` | `A ++ B`（`List.append`；先前的 `UnionL` 公理已删） | **真运算** |
| `∀/∃ x ∈ S . e` | `∀/∃ x : α, x ∈ S → e` | **真运算** |
| `A ∩ B` | **不接**：要 `DecidableEq`，核心不透明种类没有该实例。遇即整册退旧译法、进降级账 | 不冒充 |
| 数字字面量 | 改成"须为 numeric 种类"的类型变量（`1` 在计数位是 count、在概率位是 real） | — |
| 0 元谓词 | 本身即命题，`type` 留空也认（`zero_action` 不再拖整册） | — |

生成物证据（intent 的 INT-09 原文与译法，机器原文）：

```
--   原文：intent.P_pred(t, i, s) = (Σ s2 ∈ S . intent.T(s, s2, o, i) * intent.P_post(tp, i, s2))
axiom F_INT_09 (t : Nat) (i : SId) (s : SState) (S : List SState) (o : SContent) (tp : Nat) :
  (Eq (intent.P_pred t i s) (List.foldr (fun s2 acc1 => ((intent.T s s2 o i) * (intent.P_post tp i s2)) + acc1) 0 S))
```

### 2) 负例自证进 CI（`selftest_type_layer`，每次跑都跑）

不传 `--semantic` 也跑——pre-commit 调的就是 `lean_sketch --all`，所以它天生在 CI 里。

- **坏式三条必须被杀**：集合位给计数（`st_cnt(a) ⊆ st_set(b)`）、命题与计数比大小（`st_prop(a) = st_cnt(b)`）、交集未接线（`st_set(a) ∩ st_set(b) = …`）。
- **好式五条必须过，且 Lean 真接受**：∈／⊆／Σ／∪／有界量词各一条，渲成临时 `.lean` 交 Lean 编译（不是"类型推过就算"）。

机器原文（关档也打这一行）：

```
  [SELFTEST] 通过：坏式三条被杀、好式（∈／⊆／Σ／∪／有界量词）Lean 真接受
```

### 3) 边界写清（`core/law/sorts.toml` 头注＋`py/lean_sketch.py` 文档串）

- 第 17 种类 `real`（Lean `Rat`）：只给"不是整数、要算四则"的量（概率、对数比、度量、阈值）；只许落 numeric 位置；**与 count／money／time 之间没有自动升降档**，混算处只能字典二选一。
- 三个新算子（Σ／∪／有界量词）的适用与退路同上表；`∩` 与 `type` 注记写明"不接、进降级账"。

### 4) 字典与词册

| 书 | 符号 | 降级 | 关键判断 |
|---|---|---|---|
| intent | 58 | 32 → 0 | 意图/问法＝id，态＝state，子命题与包线成员＝claim，判读＝verdict，观测＝content，轨迹＝trace，账本 L＝set content，概率族＝real |
| evolution-control | 32 | 8 → 0 | 病灶/测量/基线/阈值＝real；动作＝id；投递件＝content |
| roundtrip-closure | 22 | 1 → 0 | 形态/来源/投影＝set claim；词项集/符号集＝set content；canon＝`content → content` |

`terms.toml` 补 16 条词条（每条带公开谱系锚点），符号表 26 条提 `stable`（其余 87 条已填 type 的留 `proposed`：类型是推出来的、词是编的，两回事）。

---

## 二、降级曲线（每改一批真跑）

```
基底 7212fb8：              109｜已定类型 41｜typed 3（blobstore／evidence／session-convergence）
＋引擎扩能＋real（桩版）：    109
＋intent 58 条：             77｜typed 4（＋intent）
＋evolution-control 32 条：   69｜typed 5（＋evolution-control）
＋roundtrip-closure 22 条：   68｜typed 6（＋roundtrip-closure）
＋词册 16 条／stable 26：     68
＋引擎改真运算（本轮）：       68（关键：Σ／∪／∈／⊆ 从桩换成真运算，一本书都没掉回去）
```

末次开档（`--all --semantic`）机器原文节选：

```
  [SELFTEST] 通过：坏式三条被杀、好式（∈／⊆／Σ／∪／有界量词）Lean 真接受
  [PASS] agent-runtime｜公式 43｜降级 18｜语义 fallback
  [PASS] context｜公式 29｜降级 16｜语义 fallback
  [PASS] evolution-control｜公式 8｜降级 0｜语义 typed
  [PASS] intent｜公式 27｜降级 0｜语义 typed
  [PASS] lease｜公式 14｜降级 7｜语义 fallback
  [PASS] memory｜公式 15｜降级 9｜语义 fallback
  [PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed
  共 14 本：绿 14、红 0｜总耗时 3.27s
degraded = 68
```

其余定点门：

```
symbols → {"status":"ok","problems":[],"rows":560,"missing_in_table":[]}
terms   → {"status":"ok","terms":124,"claim_terms":66,"enrolled":66,"problems":[]}
ruling  → {"status":"ok","rulings":83}（格式与引用全绿）
```

关档不变式（不传 `--semantic`）：`python3 py/lean_sketch.py --all` 后
`git status --porcelain generated/lean | wc -l` → `0`；`git diff 7212fb8 HEAD -- generated/lean | wc -l` → `0`
（关档 111 处降级原样，一字节没动；selftest 只加检查、不改产物）。

---

## 三、疑似语义缺陷：11 条（本轨主产出）

**判据**：同一个名字在册里被当成两种不可比的东西用。类型层因此判不了；因为书是"一条式子定不了就整册退旧译法"，所以**一处撞名锁一整册**。

> **agent-runtime／context 一处没降，不是类型没填够，而是条文一词多义——同一个名字在册里当两种东西用。**

### agent-runtime（18 处降级，4 处硬冲突）

| # | 位置 | 两种用法 | 探针原文 |
|---|---|---|---|
| 1 | `canon`：AGT-15 `canon((subj(e), declared_effect(e), declared_risk(e)))` | 这里吃**三元组**；RT-01／NPL-02／NPL-11／ONT-20 吃**字节串** | `类型对不上 prod(...) vs content （canon 的实参）` |
| 2 | `refs`：AGT-20 `∃ e . e ∈ refs(L)` | 这里吃**账本**；EVI-03／EVI-04 是 `claim → set evidence`（一条断言引了哪些证据） | `类型对不上 set(content) vs claim （refs 的实参）` |
| 3 | `deliverable`：AGT-19 `ev(c, deliverable(s))` vs AGT-29 `deliverable(s) → …` | 一处是**项**（交付物本身），一处是**谓词**（"是交付物"） | `类型对不上 claim vs Prop （→ 左侧）` |
| 4 | `effect`：AGT-10 `effect(d) ∧ …` vs AGT-44 `effect(d1) ⊆ effect(d2)`（AGT-42 又拿它做值比） | 一处是**谓词**（有副作用），一处是**集合**（作用域），一处是**值** | `类型对不上 Prop vs set(...) （⊆ 左侧应为集合）` |

### context（16 处降级，2 处硬冲突）

| # | 位置 | 两种用法 | 探针原文 |
|---|---|---|---|
| 5 | `declared`：CTX-13 `declared(shared(a,b))` / CTX-14 `declared(budget(a))` / CTX-15 `declared(kind_of(s))` | 万能元谓词：一处喂**集合**、一处喂**计数**、一处喂**种类**；agent-runtime AGT-01／02／04 又喂章程、工具、版本 | `该位置要 ordered 种类，实为（set(...)）（declared 的实参）` |
| 6 | `tokens`：CTX-02 `tokens(ctx(a,t))` vs CTX-16 `tokens(s)` | 一处吃**整份上下文**（一组小节），一处吃**单个小节**——条文省掉了"上下文＝小节集合"这条投影 | `类型自指 ?130 （slot_of 的实参）`（链式后果） |

### 其余四本（逐条）

| # | 书（降级） | 位置 | 两种用法 | 探针原文 |
|---|---|---|---|---|
| 7 | lease（7） | LSE-04 `expired(l)` vs LSE-13 `count(expired(b))` | 谓词（"这张租约到期了"）vs 集合（"这一批里失败的"） | `类型对不上 content vs claim （expired 的实参）` |
| 8 | memory（9） | MEM-04 `len_each(injected) ≤ L` | `L` 在意图册/账册是**账本集合**，这里是政策件的**每条限长（计数）**（memory.toml 头注自己也写"L 是自由变量"） | `算子 ≤ 的操作数不是 ordered 种类（set(content)）` |
| 9 | nameplate-registry（1） | NPL-11 `canon(x) ≠ nil` vs NPL-12 `gate(s) ≠ nil` | `nil` 一处跟 **content** 比、一处跟 **claim** 比（空内容 vs 空值）；ONT-08／12／16／17、AGT-33 还有别的受事 | `类型对不上 content vs claim （gate 的实参）` |
| 10 | tide-transaction（8） | GRA-04 `cycle(plan)` vs GRA-06 `cycle(G)` | 一处吃**计划**（被 P2 的 `reject : state` 钉成 state）、一处吃**依赖图**（集合）；`edge.all` 同病（TID-11／THM-01 吃图，ONT-11 吃计划） | `类型对不上 set(...) vs state （cycle 的实参）` |
| 11 | layer-boundary（9） | ONT-01 `(In : I → Fmt) ∧ (Out : I → Fmt) ∧ …` | **把类型声明写进了命题位**——这不是命题，是签名声明 | `` `type` 注记不是 Lean 类型 `` |
| 11b | 同上 | ONT-02 `edge(D, D) = 0` | 谓词与 0 比（特征函数两读）；旧译法有这条特例，语义档没接 | `该位置要 numeric 种类，实为（Prop）（= 两侧）` |
| 11c | 同上 | ONT-23 `verdict(gate(c)) = pass` | `verdict` 一处吃 **claim**（一次判读），一处吃 **id**（EVC-04 的判读件） | `类型对不上 claim vs id （verdict 的实参）` |

**投影**：这些撞名按拆名处置后，7 本书 68 处降级**全部归零**。

---

## 四、撞名拆分提案（P5-B 的输入）

> 本轨**不改条文**：拆名要改编模型书条文、触发身份波与 rebase 申报，须单独成批走证据签。
> 下表每行＝一处拆分：原名 → 两个新名、各自种类、各自出现的公式、可分性。
> 「机械可分」＝看实参形状就能判；「要裁量」＝两种读法都讲得通，得人定语义。

| # | 原名 | → 拆成 | 种类 | 各自出现于 | 可分性 |
|---|---|---|---|---|---|
| 1 | `canon` | `canon` | `content → content` | RT-01、NPL-02、NPL-11、ONT-20、AGT-16 | **机械**（看实参是不是字节串） |
|   |   | `canon_tuple` | `prod content (prod content content) → content` | AGT-15 | |
| 2 | `refs` | `refs` | `claim → set evidence` | EVI-03、EVI-04 | **机械**（实参是账本即下一条） |
|   |   | `ledger_refs` | `set content → set content` | AGT-20 | |
| 3 | `deliverable` | `deliverable` | `id → claim` | AGT-19 | **机械**（项位 vs 布尔位） |
|   |   | `is_deliverable` | `id → Prop` | AGT-29 | |
| 4 | `effect` | `has_effect` | `id → Prop` | AGT-10、ONT-08、ONT-12 | **半机械**：谓词/非谓词机械；但 |
|   |   | `effect_set` | `id → set claim` | AGT-44、AGT-42 | AGT-42 究竟是"效果值"还是"作用域集"**要裁量** |
| 5 | `declared` | `declared_set` | `set claim → Prop` | CTX-13 | **要裁量**（这是万能元谓词，见 §五-3 的机制选项） |
|   |   | `declared_count` | `count → Prop` | CTX-14 | |
|   |   | `declared_kind` | `set content → Prop` | CTX-15、CTX-22 | |
|   |   | （另议）`declared_thing` | 章程/工具/版本/效果/形态/目录：AGT-01、AGT-02、AGT-04、AGT-15、MEM-10、ONT-25 | |
| 6 | `tokens` | `ctx_tokens` | `set content → count` | CTX-02、CTX-14、CTX-27、AGT-14 | **机械**（一组 vs 一个） |
|   |   | `tokens` | `content → count` | CTX-16 | |
| 7 | `expired` | `is_expired` | `claim → Prop` | LSE-04、LSE-08 | **机械**（谓词位 vs `count(...)` 里） |
|   |   | `expired_set` | `claim → set claim` | LSE-13 | |
| 8 | `L` | `L` | `set content`（账本） | AGT-03/15/20、ANC-04/05/06、CTX-19、INT-23/24/25/26、ONT-22、GRA-02、TID-03/04/07/10、AUD-04/05/10 | **机械**（memory 那处是政策参数，不是账本） |
|   |   | `max_len` | `count`（每条限长） | MEM-04 | |
| 9 | `nil` | `nil` | `content`（空内容） | NPL-11、ONT-08（`sig(i) = (nil, Raw)` 需一并定 sig 的种类） | **要裁量**（`nil` 是跨种类"空值"，也可能该立泛型） |
|   |   | `none` | `claim`（空值） | NPL-12、AGT-33、ONT-16、ONT-17 | |
| 10 | `cycle` | `cyclic_graph` | `set claim → Prop` | GRA-06、GRA-07、GRA-08 | **要裁量**（连坐 `reject`：blobstore 的 `reject : state` 与潮汐的 `reject(plan)` 也要一并定） |
|   |   | `cyclic_plan` | `state → Prop` | GRA-04 | |
| 11 | `edge.all` | `edges_of_graph` | `set claim → set claim` | TID-11、THM-01 | **要裁量**（ONT-11 的 `plan.of(c)` 是图还是计划，须先定） |
|   |   | `edges_of_plan` | `state → set claim` | ONT-11 | |
| 12 | `verdict` | `verdict` | `claim → verdict` | ONT-23 | **机械**（claim vs id：一次判读 vs 判读件） |
|   |   | `verdict_of` | `id → verdict` | EVC-04 | |
| 13 | （不是名字，是式形）ONT-01 | 把 `(In : I → Fmt)` 这类**类型声明**从命题位移出 | — | ONT-01 | **要裁量**（要定"书里允不允放声明"这条立法） |
| 14 | （不是名字，是读法）ONT-02 | `edge(D,D) = 0` → `¬edge(D,D)`（或语义档接特征函数两读） | — | ONT-02 | **机械**（旧译法已有此特例，语义档照抄即可） |

**另有两处"能过但语义勉强"，建议 P5-B 一并看**（不算撞名，已由本批字典统一强行对齐）：

- `state`：P2 定为 `claim → state`（证据册"一条断言的态"），本批把**代理**（AGT-21/22/25）与**租约**（LSE-01…05）都当 claim 才过——语义上是把代理/租约说成"断言"。建议 `agent_state` / `lease_state`。
- `reject`：P2 定为 `state`（blobstore BLOB-03），潮汐 GRA-04 的 `reject(plan)` 也是 state——靠"计划＝状态"勉强对齐。

---

## 五、需人签处

1. **第 17 种类 `real`（Lean `Rat`）**：属立法级增量（sorts.toml 的 registry 有它之前，它只是待签草稿里的一条）。边界已写进 sorts.toml 头注：只落 numeric 位置、不与计数/金额自动升降档。
2. **两处建模妥协请过目**：
   - 概率族按 `real` 记——唯一不撒谎的可选（count/money/time 都不对）；
   - `intent.cum_mis` 的步数 `n` 按 `real` 记（INT-17 是 `delta * n`：增益率×步数；数值塔没建，混算处只能取宽的）。
     要严格就引数值塔（count→real 隐式升降档），那是另一批。
3. **§四 的 14 条拆分裁定**（12 处撞名＋2 处式形）：裁完这套，68 → 0。
4. **`declared`／`nil` 这类"万能元谓词/空值"**：拆成若干具体谓词，还是立"符号多读/泛型"机制？后者是立法级，且会让降级数这个指标变钝（任何判不了的都能声明成泛型），我的建议是**只在"同一概念确实按受事变型"处用**，其余一律拆名。

---

## 六、坑（给下一批踩过的人）

1. **一条式子定不了 → 整册退旧译法**（P2 的合档设计）。所以填类型是**整册**收益：填 99% 等于 0%。本批 4 本书都栽在 1～4 条式子上。
2. **探针别用"整本书塞进一个 Inferencer"**：异常会留脏束定环境，同名自由变量会跨公式并成一个类型，报出成片假"重名遮蔽"。正确姿势：每公式前清 `env`/`binder_ty`/`free`，只共享符号类型替换表。
3. **数字字面量原先钉死 `count`**：`1 - eps0` 在概率位必然报错，逼人把概率谎报成计数。改成"按上下文定"才顺。
4. **0 元谓词**填不了 `type`（字段必须空），旧逻辑会让整册判不了。
5. **桩与真运算要分清**：先把 Σ／∪ 做成 `SumL`／`UnionL` 公理桩能立刻把数字打下来，但那是"给降级改名"。本批按裁定改成 `List.foldr`／`List.append`／`List.Mem`／∀-包含，读数一分没变——说明这三本要的是**真语义**，不是更漂亮的桩。
6. **`∩` 做不成真运算**（要 `DecidableEq`，核心不透明种类没有实例）。别为它发明公理桩。
7. **字典是跨书共享的**：`state`／`refs`／`canon`／`hash`／`L`／`nil` 一份签名喂所有书，一册填得舒服另一册就撞墙。落类型前先算跨册一致。

---

## 七、没做完／下一步

1. **agent-runtime（18）、context（16）一个字没填**：撞名（§三），填一半会让读者以为"只差一点"。
2. **87 条已填 type 的符号仍 `proposed`**（未编词条）。
3. **没做**：符号多读／泛型、数值塔、`type` 注记的语义档处置、`∩`。
4. **下一步（按性价比）**：
   ① 裁 §四 的 14 条（拆名），裁完 68 → 0，且 agent-runtime／context 只需补字典（探针已把类型约束算好）；
   ② 定 `real` 与两处妥协的名分；
   ③ 若不愿拆名，再议"符号多读"机制（立法级）；
   ④ 最后才铺剩下 405 个未定符号。

---

## 八、交付清单（分支 law/p5a-heavy-types）

```
2cade86 feat(lean): 语义档扩能——有界量词／Σ／并集接线＋数字字面量按上下文定种类＋实数种类
90bbedf feat(law): 意图册符号填真类型（58 条）——降级 32→0
8f93cfc feat(law): 进化控制册符号填真类型（32 条）——降级 8→0
5d8234d feat(law): 往返闭包册符号填真类型（22 条）——降级 1→0
31b15cb docs(law): 词册补 16 条＋符号表 26 条提 stable（类型层的落点）
58f48e7 docs: P5-A 重债书类型化报告——109→68、11 处撞名待裁
2f26101 chore: P5-A 补笔——AGENTS 随新报告续鲜＋执法候选面重渲＋门禁台账落盘
（本笔）feat(lean): 语义档改真运算（List.foldr／append／Mem／∀-包含）＋负例自证进 CI＋边界写清
```

模型书（`core/mathematical-model/*.toml`）**零改动**；`py/gates.py`、`cli-registry.toml`、`gate-wiring.toml`、
`model-coverage.toml`、`py/witness/` 均未碰。

---

## 九、收口 taskbook close（`--base integ/p0-p6`，原样贴）

```
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-p5a-heavytypes（分支 law/p5a-heavy-types／基线 integ/p0-p6）
基线红名单来源：台账最近一行（commit=2f261018）（1 道红）
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件（找 ['runtime/tests/test_*.py', 'runtime/proofs/**', 'experiments/rigs/**/test_*.py']）
      复现：git log --oneline master..HEAD && git diff --name-only master...HEAD
  ✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名（test_*.py）
      复现：cd runtime && python3 -m unittest discover -s tests -k <考题件名>
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 1 道：聊天口；基线来源：台账最近一行（commit=2f261018））
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「docs」＋批号描述在位＋主题行合固定模板
── 合计：2/5 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "reject", "detail": {"failed": 2, "baseline": ["聊天口"], "baseline_source": "台账最近一行（commit=2f261018）"}}
```

**剩下两红的性质**：close 闸要求每个分支都带 `runtime/tests/test_*.py` 考题件；本轨是法源侧字典＋类型层批，
按令不许碰 `runtime/`（他窗在制），故这两红是结构性红，不是本批遗漏。全量门只由 close 自己跑了两趟（按令我没另跑）；
两趟对照只剩「聊天口」一道环境红，且它就是基线红名单里那一道（不劣于基线）。

