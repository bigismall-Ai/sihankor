# 证明证书 · 入册格式（证书与公理同居 `_axioms/`）

公理的证明不进公理正文；入册的是证书指针。证明文件**与它的公理同居 `_axioms/`**，
同名换后缀（`AX-APPEND.toml` ↔ `AX-APPEND.lean` ↔ `AX-APPEND-CHECK.md`），
公理件只在 provenance 里加一个可选 certificate 字段。
不另开 `_proofs` 分区：证书是公理的附件，附件离本体最近才不漂（同 gloss 与公式同文件之理）。
一件公理至多一张证书。本件随裁定 `axiom-upgrade` 立制，签发生效前不入册执法。

公式级证书同理住**公式本身的模型书**（`[[formula_certificate]]`），不另开证明登记处；
证明文件住分析档法源树 `core/law/axioms/analysis/`（按 proof 路径分档，见下）。

## 执法边界：Lean 只进 CI，不进运行时（用户裁定）

- 证明器（Lean 等）**只在 CI 里被调用**：跑 check 命令、核 hash。
- 运行时（加载器、潮汐、审计、性质测试）**一律不得调用证明器**，只读 provenance 里的证书指针与 hash。
- 任何运行时代码出现对 lean/lake 的调用即红——证明器与运行时零调用，与「工具间零调用」同一条纪律。

## 证书分两档：公理证书（核心档）／公式级证书（分析档）

证书绑定对象分两类，规矩分开写、互不吞并：

| 档 | 绑定对象 | 住哪 | 规矩 |
|---|---|---|---|
| 公理证书 | `axiom_id`（公理件） | 公理件 provenance.certificate | 文件名＝公理名换后缀、`axiom_id` 对表——**本档规矩一字未动** |
| 公式级证书 | `fact_id`＋`theorem`（模型书公式 ↔ 分析档定理） | 模型书 `[[formula_certificate]]` | 档位由 `proof` 路径前缀机械判定（`core/law/axioms/analysis/`＝分析档）；核心档不收公式级证书 |

分析档（`core/law/axioms/analysis/`）可引 mathlib、只进 CI、不进运行时（承
`core/law/rulings/lean-semantic-tier.md` §二③「证书件 proof 路径即档位」）。
证明文件不必与公式同名——绑定靠 `fact_id` 与 `theorem` 两格，不靠文件名。

## 证书 schema（公理件 provenance 可选字段）

```toml
[[axiom]]
axiom_id = "AX-APPEND"
statement = "¬∃ d . d(append(L, e)) = L"
provenance = { ruling = "axiom-upgrade",
               source = "core/mathematical-model/_rulings/axiom-upgrade.md",
               certificate = { prover = "lean4",
                               proof = "core/law/axioms/AX-APPEND.lean",
                               check = "lean core/law/axioms/AX-APPEND.lean",
                               hash = "sha256:<证明文件内容哈希>" } }
```

四格语义：

- prover：验书记名（lean4、性质测试器等）。性质测试算证书的证据档——证据不是证明，
  挂证据档证书的公理在裁定里写明档位，不得冒充形式证明。
- proof：证明文件路径，与公理同居 `_axioms/`，文件名＝公理文件名换后缀。
- check：一条命令（禁管道），**CI 原样执行**；退出码 0＝绿，非 0＝红。
- hash：proof 文件内容的 sha256；防「证着 A 提交 B」。

## 公式级证书 schema（模型书 `[[formula_certificate]]`）

```toml
[[formula_certificate]]
fact_id = "CONV-07"
theorem = "Analysis.dist_iterate_fixedPoint_le"
prover = "lean4"
proof = "core/law/axioms/analysis/Convergence.lean"
check = "lake --dir <formal_lean_workspace> env lean core/law/axioms/analysis/Convergence.lean"
hash = "sha256:<证明文件内容哈希>"
```

五查（任一红即整门红；与公理证书同一套四格，另加定理绑定）：

1. `fact_id` 在册（模型书里有这条公式）；
2. `proof` 文件存在、`hash` 与文件现内容一致；
3. `theorem` 在 `proof` 文件里有 `theorem`／`lemma` 声明（带不带命名空间前缀都认）；
4. `check` 命令原样执行，退出码 0；
5. `#print axioms` 输出里解析到该定理的依赖表（拿不到即红，不默认空集）。
   解析到的行落 `generated/lean/axioms-used.tsv`（第一列记 `fact_id`）。

`check` 从仓根执行；分析档的 lakefile 在 `lean/analysis/`，故用 `lake --dir lean/analysis …`
形（禁管道、单命令直跑）。核心档证书若被写成公式级（proof 不在 `analysis/` 前缀）即红——
核心档仍走公理证书那条路，不混档。

## 语句级链接件（C1 批，2026-12-04）：模型级与公式级的分界

上面五查只核「定理名在证明文件里有声明」，**不核定理语句是否就是那条公式**。
因此一张证书可以只证「公式在某个手写模型里的一条实例」（如 BLOB-01 的往返实例），
却在读数上被当成「公式本身被证明」。链接件把这条缝补上：它是证书与公式之间的桥，
逐字重录公式、逐字重录定理语句、并把公式符号映射到定理里的 Lean 名。

`[[formula_certificate]]` 增一个**可选**字段 `link`，指向 `core/law/axioms/links/`
下的一件链接件（法源面，改它随裁定／签核走）：

```toml
# core/law/axioms/links/CONV-01.link.toml
[statement_link]
fact_id = "CONV-01"
theorem = "Analysis.conv01"
proof = "core/law/axioms/analysis/ConvergenceRate.lean"
formula = "((finite(Tests) ∧ (∀ s . F(s) ⊆ Tests)) → wf_subset(pow(Tests)))"
statement = "{α State : Type*} {Tests : Set α} (hfin : Tests.Finite) (F : State → Set α) (_hsub : ∀ s, F s ⊆ Tests) : wf_subset (Set.powerset Tests)"
symbol_map = [ { symbol = "finite", lean = "Set.Finite" },
               { symbol = "pow", lean = "Set.powerset" },
               { symbol = "wf_subset", lean = "wf_subset" } ]
```

字段闭集：`fact_id`／`theorem`／`proof`／`formula`／`statement`／`symbol_map`，
六格缺一即红。另有一个 B1 批新增的可选第七格 `prelude`（定义层出处，见下）。各格语义：

- `fact_id`／`theorem`／`proof`：必须与证书逐字相同（指同一条公式、同一个定理、同一份证明）。
- `formula`：公式原文，必须与模型书 `expression` 逐字相同（空白归一）。
- `statement`：定理语句原文（Lean 名字之后到第一个 `:=` 之前），必须与证明文件里
  该定理的语句逐字相同（空白归一）。
- `symbol_map`：非空的符号桥；每条的 `symbol` 必须真在公式里出现，`lean` 的短名
  必须真在定理语句里出现。
- `prelude`（B1 批可选第七格）：定义层文件（如 `core/law/axioms/models/nameplate.lean`），
  公式符号在这个文件里落成 `def`。`py/formula_link.py` 用它把定义层前置到证明文件，
  再跑语句链接闸；缺 `prelude` 的链接件过不了该闸（fail-closed）。

三态口径（`certificates.py` 与 `four_numbers.py` 共用同一判法）：

| link | 状态 | 含义 | 进「公式级有定理」？ |
|---|---|---|---|
| 缺 | `none` | 模型级：定理名＋证明可验，但只证某模型实例 | 否（进「模型级定理」） |
| 在且六格对上 | `linked` | 公式级：公式、定理语句、符号桥逐字对上 | 是 |
| 在但验不过 | `broken` | 红：链接件缺件／指空／语句或公式对不上 | 否（证书门已红） |

**fail-closed**：写了 `link` 就必须验过；验不过整张证书红，不因「写了 link」放行。
机器只保证「说的是同一条公式、同一个定理、同一句语句」；符号映射的语义正确性
由链接件的评审与签核承担（与证书本身同一道签核面）。

负例常驻证书门自测：link 指空必红、链接公式与模型书不一致必红、符号桥指空必红、
全对上才判公式级、无 link 只判模型级且不红。四数报账的负例另测「模型级不进公式级」。

**语句闸（B1 批，2026-12-04，第十三道门「语句链接」）**：链接件只保证三处文字对得上，
仍不保证「定理的类型真的等于公式」。`py/formula_link.py` 从与 `py/lean_sketch.py`
语义档同一棵 AST 重渲公式类型，把定理当证明项喂 `example : <渲染类型> := <定理>`——
只有定义等价才编译过；把 `∧` 写成 `∨`、或把定理证成 `True`／别的命题，当场红并点名
fact_id。负例两型常驻（`formula_link.py --selftest`），闸可杀才准铺量。

## 升格流程（四步，缺一即红）

1. 裁定换锚：公理 provenance 的 ruling 指针换成升格裁定（立法锚→证明锚）。
   语句一字不动则版本不变（版本＝sha16(规范语句)，不吃 provenance），零指纹波。
2. 证书指针：certificate 四格填齐；证明文件与公理同居 `_axioms/`。
3. rebase 申报：语句动了才要——走既有 `core/rebases/` 规矩（旧→新逐字申报）
   并让潮汐把波传给下游；语句未动不得借升格改写公理。
4. CI 校验：对每张在册证书原样跑 check 命令＋核 hash；任何一格红即整门红。

## 验货门（有证必绿）

- 有 certificate 的公理必须 CI 校验绿：check 退出码 0、proof 文件存在、
  hash 与文件现内容一致、所指 axiom_id 在册。四查任一红即拦。
- 证书不得静默摘除：摘除须裁定（不留豁免清单——豁免清单是第二个说了算的地方的苗头）。
- 重新证明（换证明器或重写证明文件、语句未动）：只更新 hash，不算指纹变更、无须 rebase。

## 执法范围（当前）

- 公理证书：八条在册（六条 `proof` 档＋两条 `property` 证据档），每跑证书门原样
  执行 check＋核 hash。
- 公式级证书：十九张在册。四张旧证书（BLOB-01／TID-06／CONV-01／CONV-07）**均无
  链接件**，按 C1 口径如实落「模型级」；B1 批新增 12 张铭牌书证书
  （NPL-01/02/05/07/08/09/10/11/12/13/14/17）带链接件且过语句闸，落「公式级」。
  C-ledger 批把 PGL-04 由模型级升级为公式级（F_PGL_04＋链接件），并新增
  PGL-09／14 两张公式级证书。读数：公式级 15/262＋模型级 4/262（分列）。
  C1 批逐条判定见 `REPORT-c1-certlink.md`，B1 批见 `REPORT-b1-nameplate.md`，
  C-ledger 批见 `REPORT-c-ledger.md`；铭牌书未证的 6 条与 ledger 未证的 4 条
  登记在 `links/ASSUMED.toml`。
- 负例夹具：证书门自测常驻七组——公式级证书指向真定理必绿；指向不存在定理／hash 不符必红
  （另有非分析档即红一组）；链接件指空／公式对不上／符号桥指空必红；链接件齐全才判公式级；
  无 link 判模型级且不红。
- 半升格公理（AX-ALPHA、AX-CANON-SUBSET、AX-REP）可挂性质测试证书：
  check 指向 `PYTHONPATH=py python3 py/prop_tests.py` 形命令；
  证据档位在对应升格裁定里声明「性质测试＝证据不是证明」。

## 证据档证书（property）——证据不是证明

六条 Lean 证明之外，无形式证明可挂的公理可挂**证据档**证书：`prover` 记性质测试
类验书名（证书门识别词含 `prop-tests`／`property` 等，档位现算为 `property`），
四格照旧。证据档与证明档**不混档**：`property` 只说明「按可测律反复测过且全绿」，
不说明定理成立；裁定与报告里必须明标「证据档」。

- `check`：性质测试全跑，一条命令、禁管道——
  `env PYTHONPATH=py python3 py/prop_tests.py`；退出码 0＝绿。
- `proof`：指向**真实存在的共享脚本**（性质测试住 `py/prop_tests.py`，一个脚本承多族）。
  证据档**免**「文件名＝公理名换后缀」一查：那条查是 Lean 档的形态（每个公理一份证明件），
  性质测试没有这种形态；用同名空软链去凑文件名＝假结构（只满足检查字面、绕过检查本意）。
- `selector`：证据档**必填**，写明该公理对应哪个测试族（如 `AX-GLOSS`／`AX-LEX`）；
  证书门核它非空且真出现在 `proof` 脚本里——指向哪个族机械可验。
- `hash`：钉 `proof` 脚本现内容的 sha256。脚本一改，hash 立刻不符转红，逼重挂证据
  （与「重新证明只更新 hash」同一条口径；多族共享脚本则同批全部重挂）。
- 分叉只发生在第二查：Lean 档（`prover == "lean4"`）的文件名查**一字未改**；
  证据档（`prover != "lean4"`）改查 `selector`。门自测常驻两条负例：证据档缺 `selector`
  必红、Lean 档文件名不符必红（证明第二查没有整体放水）。
- `scope`（provenance 顶层字段，与 ruling／source 平级）：证据档**应写**三件——
  ①字面读法经性质测试证伪的实数（如「二元组读法 255/255 对不等」「逐字读法 0/262 通过」）；
  ②本证书钉的是收窄后的哪个口径（立法读法／词面函数读法）；
  ③这是证据档不是证明，只证律、不证立法选择。
  目的：半年后读这条公理的人一眼看到「它字面不成立、我们钉的是这个口径」，不必重踩。
  `scope` 只说证书范围，**不改 statement**（公理版本＝sha16(规范语句)，不吃 provenance）。
- 档位声明：证据档公理在报告与裁定里写明「性质测试＝证据不是证明」，不得冒充形式证明。

在册证据档（2026-12-03，T6 公理性质测试批）：

| 公理 | 可测律 | 测试面 | 口径告示 |
|---|---|---|---|
| `AX-GLOSS` | `hash(pair(Phi,G)) = hash(Phi)`（人话不进指纹） | `py/prop_tests.py` 的 AX-GLOSS 族：理想哈希投影对消＋`derive_identity` 实现面同式异话同身份（255 对真语料）＋异式异身份负对照 | statement 只在 `pair` 取**指纹投影**时成立；把 `pair` 读作二元组、哈希取理想单射时该式不成立——测试钉住立法读法，未改 statement 一字 |
| `AX-LEX` | `∀ x . registered(x) → terms(x) ⊆ W`（W＝`core/law/terms.toml`） | `py/prop_tests.py` 的 AX-LEX 族：262 条材料断言声明词逐词对册＋机械切词命中对册＋纯词册正样本＋越册新词负样本 | `terms(x)` 按本仓机械定义是**词面函数**（声明词／切词命中），非「整段文本每个字词」；逐字读法在真语料 0/262 成立，只作观察记录，不改 statement |

## 消费方

- CI：check 命令执行＋hash 核对，是验货门的机械执行者。
- 升格裁定：换锚指针的落点；证书档位（证明／证据）在裁定里声明。
- 公理册加载器：只读 provenance 指针，不解析证明内容——证明器与加载器零调用。
