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
check = "lake --dir lean/analysis env lean core/law/axioms/analysis/Convergence.lean"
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
- 公式级证书：首张 = `CONV-07 ↦ Analysis.dist_iterate_fixedPoint_le`
  （`session-convergence.toml` 的 `[[formula_certificate]]`；分析档，本机 Lean 4.35.0 校验通过）。
- 负例夹具：证书门自测常驻两组——公式级证书指向真定理必绿；指向不存在定理／hash 不符必红
  （另有非分析档即红一组）。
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
