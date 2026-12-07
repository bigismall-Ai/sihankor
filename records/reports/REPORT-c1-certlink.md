# C1 语句级链接批报告：把「公式级有定理 5/262」改成诚实口径

- 工作树：`/Users/moc/workspaces/SiAgent/sihankor-wt-c1-certlink`
- 分支：`fix/cert-link`（租约 `ls-7be246eb02bcbf35`，基底 `master@cfa7c9c4`）
- 侦察依据：`experiments/rigs/theorem-line/T0-scout.md`
- 本批结论：**公式级有定理 0/262；模型级定理 5/262**。此前报的「5」是 5 个定理名
  绑在 fact_id 上，属于模型级被当公式级，不是新增证据丢失。

---

## 〇、前因后果（给并行的其他会话）

T0 侦察发现：`py/certificates.py` 的公式级证书只核四件——定理名在证明文件里有声明、
proof 存在、hash 对得上、`#print axioms` 解析得到；**它不核「定理语句是否就是那条公式」**。
于是 `four_numbers.py` 报的「公式级有定理 5/262」实际是「5 条定理的名字绑在 fact_id 上」，
其中多条只证了某个手写模型里的实例（如 blobstore 的往返）。这不是造假，是口径没分层。
本批只做一次**纠虚**：把概念补进数据面、把读数拆成两档、用负例证明闸能杀，
不新增定理、不追数字。

## 一、五张证书逐条判定（复核 T0）

判定规则（本批写死）：**找不到链接件就判 `model_only`**，不猜、不为保数补假链接。
五张逐条如下。

### 1. BLOB-01 — `model_only`

- 公式（`core/mathematical-model/blobstore.toml`）：`∀ b . get(put(b)) = b`
- 定理语句（`core/law/axioms/BLOB-01.lean:78`）：
  `{Addr Bytes : Type} [DecidableEq Addr] (addr : Bytes → Addr) (b : Bytes) (s : Store Addr Bytes) : get (addr b) (put addr b s) = some b`
- 依据：证明文件里的 `get`／`put` 是本文件自定义的只追加日志操作（`:45`／`:50`）；
  生成骨架 `generated/lean/blobstore.lean` 的 `get/put` 是另一组 `axiom`，两者无 import、
  无类型级绑定，也没有链接件。证的是「日志模型里的往返实例」，不是公式里的抽象 `get∘put`。

### 2. PGL-04 — `model_only`

- 公式（`core/mathematical-model/ledger.toml`）：
  `∀ x . nodup(x) → (union(x, x) = x ∧ union(union(x, x), x) = union(x, union(x, x)))`
- 定理语句（`core/law/axioms/PGL-04.lean:97`）：
  `[DecidableEq α] (s : List α) (h : Nodup s) : uunion s s = s ∧ uunion (uunion s s) s = uunion s (uunion s s)`
- 依据：`Nodup`／`uunion` 都是证明文件自定义；公式里的 `union` 是运行时按页号并集
  （同号异字节抛错），证明文件头明写「同号异字节即拒」不在定理取值面内；无链接件。

### 3. TID-06 — `model_only`

- 公式（`core/mathematical-model/tide-transaction.toml`）：
  `(closed.test(x) → Tide(x) = commit(x)) ∧ (¬closed.test(x) → Tide(x) = rollback(x))`
- 定理语句（`core/law/axioms/TID-06.lean:57`）：
  `{Tx : Type} (commit rollback : Tx → Outcome) (ct : Tx → Prop) [DecidablePred ct] (x : Tx) : (ct x → Tide commit rollback ct x = commit x) ∧ (¬ ct x → Tide commit rollback ct x = rollback x)`
- 依据：`Tide` 就在证明文件里定义为 `if ct x then commit x else rollback x`，定理用
  `simp [Tide, h]` 展开即得——是定义式语义模型的定理；文件头也写明「不是运行时实现抽取」；
  无链接件。

### 4. CONV-07 — `model_only`

- 公式（`core/mathematical-model/session-convergence.toml`）：
  `(contracting(T, λ) ∧ (0 ≤ λ) ∧ (λ < 1) → (∀ ε . (ε > 0) → ∃ N . ∀ n . (n ≥ N) → dist(iterate(T, n, s), fixpoint(T)) < ε))`
- 证书指向的定理语句（`core/law/axioms/analysis/Convergence.lean:90`）：
  `(hT : ContractingWith K T) (x : X) (n : ℕ) : dist (T^[n] x) (hT.fixedPoint T) ≤ (K : ℝ) ^ n * dist x (hT.fixedPoint T)`
- 依据：证书指的不是公式那句 ε–N 定理（ε–N 在同文件 `:116` 的
  `exists_nat_dist_iterate_fixedPoint_lt`），而是更强的收敛率上界；即使符号被解释成
  mathlib 的 `ContractingWith`／`dist`／`Function.iterate`，证书也没声明这层强弱关系，
  且无链接件。

### 5. CONV-01 — `model_only`（五条里最接近公式级的一条）

- 公式（`core/mathematical-model/session-convergence.toml`）：
  `((finite(Tests) ∧ (∀ s . F(s) ⊆ Tests)) → wf_subset(pow(Tests)))`
- 定理语句（`core/law/axioms/analysis/ConvergenceRate.lean:73`）：
  `{α State : Type*} {Tests : Set α} (hfin : Tests.Finite) (F : State → Set α) (_hsub : ∀ s, F s ⊆ Tests) : wf_subset (Set.powerset Tests)`
- 依据：`wf_subset` 就在证明文件里定义为 `WellFoundedOn (· ⊂ ·)`，`finite→Set.Finite`、
  `pow→Set.powerset` 是直接解释，语句几乎逐字对上。但仍是一次解释选择（`Tests : Set α`、
  `⊂` 取严格包含），且没有链接件把解释与公式逐字对上；按本批口径无 link 即模型级。
  **后续若要升公式级，它是最先该补链接件的一条；本批不补，免为保数造链。**

## 二、数据面：链接件概念（`link`）

`[[formula_certificate]]` 增可选字段 `link`，指向
`core/law/axioms/links/<fact_id>.link.toml`。链接件格式（六格闭集）：

```toml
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

三态口径（`certificates.py` 与 `four_numbers.py` 共用同一判法）：

| link | 状态 | 含义 | 进公式级数？ |
|---|---|---|---|
| 缺 | `none` | 模型级：定理名＋证明可验，但只证某模型实例 | 否 |
| 在且六格对上 | `linked` | 公式级：公式、定理语句、符号桥逐字对上 | 是 |
| 在但验不过 | `broken` | 红：缺件／指空／语句或公式对不上 | 否（证书门已红） |

机械对表三道：① 链接件的 fact_id／theorem／proof 与证书逐字相同；② 链接件重录的公式与
模型书 `expression` 逐字相同（空白归一）；③ 链接件声明的定理语句与证明文件里该定理的
语句逐字相同（空白归一），且每条符号桥的公式符号真在公式里、Lean 名真在定理语句里。
格式与边界写进 `core/law/axioms/CERTIFICATE-SCHEMA.md`「语句级链接件」节。

**现有 5 张证书均无 `link`**，故全部如实落 `model_only`；没有为保 5 而补任何假链接。

## 三、读数：`four_numbers.py --md`（改后原文）

```
| 数 | 读数 | 口径 |
|---|---|---|
| 形状 | 262/262 条公式（15/15 本书绿） | lean_sketch 骨架类型检查 |
| 双向见证 | 262/262 条公式 | py/witness/*.toml 正反夹具 |
| 推导边 | 198 条（红 0／已判定 198／判不了 0） | derive_check 现算 |
| 公式级有定理 | 0/262 条公式 | 证书带可验链接件（定理语句与公式逐字对上） |
| 模型级定理 | 5/262 条公式 | 只有定理名＋证明，只证某模型实例（不进公式级） |

附注·公式级 vs 模型级：公式级要求链接件把公式原文、定理语句与符号映射逐字对上；模型级只证明某条具体模型（如往返实例）成立，不等于抽象公式本身成立——两者不可相加、不可互相顶替。
附注·公理 8 条：proof 6／property 2／counterexample 0／none 0；公理底座齐全 257/262（只说明假设有证明，不等于公式成立）
语义降级 0 处（--semantic）｜欠账三态：绿（绿 8／黄 0／红 0）
```

JSON 明细（节选）：

```json
"formula_theorems": {"formula": 0, "model": 5,
  "formula_facts": [],
  "model_facts": ["BLOB-01", "CONV-01", "CONV-07", "PGL-04", "TID-06"],
  "broken": [], "named_only": []}
```

**口径变化如实写明：之前报的 5 是模型级被当公式级；公式级现在是 0。**

## 四、负例（真跑，三条全红/不计）

用真实文件走 `check_formula_one` 与 `four_numbers.classify_formulas`：

```
== 负例①：只有 theorem 名、没有 link ==
check_formula_one -> PASS(绿) | link_status = none | scope = model
四数分类 -> {"formula_level": [], "model_level": ["BLOB-01"]}

== 负例②：link 指向不存在文件 ==
check_formula_one -> FAIL(红) | link_status = broken | detail = 链接件验不过：链接件不存在：core/law/axioms/links/NO-SUCH.link.toml

== 负例③：link 公式与模型书对不上 ==
check_formula_one -> FAIL(红) | link_status = broken | detail = 链接件验不过：链接件的公式与模型书 formula.expression 不一致

== 负例③b：link 语句与证明文件里的定理语句对不上 ==
check_formula_one -> FAIL(红) | link_status = broken | detail = 链接件验不过：链接件声明的定理语句与证明文件里的定理语句不一致
```

常驻自测（每次跑门真跑）：

```
$ python3 py/four_numbers.py --selftest
  [PASS] 只有正例的假公式不进双向见证
  [PASS] 正反齐备的假公式进双向见证
  [PASS] 只有定理名、没有 link 的证书算模型级、不进公式级
  [PASS] link 语句与公式对不上 → 红，两端都不计
  [PASS] 只有链接件验过的证书才算公式级（正例不被误伤）
{"tool": "four-numbers", "status": "ok", ...}

$ python3 py/certificates.py --selftest
  负例自证绿：……（含夹具⑨ link 指空必红、⑩ 公式对不上必红、⑪ 齐全才判公式级、
  ⑫ 符号桥指空必红、⑬ 无 link 判模型级且不红）
{"tool": "certificates", "status": "ok", "detail": {"selftest": "green"}, ...}
```

## 五、环境误报修复（不改 gate 判据）

新工作树报 `env_missing` 的根因是**没有装配共享缓存**（主检出的
`lean/analysis/.lake/packages` 是软链，新树默认没有），不是 mathlib 没装。
本批：

- 新增 `docs/worktree-lean-cache.md`：症状、19 秒修法、为什么门不自动装（自动装会把
  「没验」静默变成「跑过了」，是另一种假绿）。
- `py/certificates.py` 头注「环境探针」段加同一句提醒与指针。
- **门判据一字未改**：`env_missing` 仍如实记「没验」，不转绿、不当证明失败。

实测：本工作树装缓存前 11 绿（2 条 `env_missing`），跑
`bash experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree "$PWD" --verify`
（`lake build` 14 秒）后 13/13 绿、环境缺件 0。

## 六、验收

- 五张证书逐条判定表：见 §一（全部 `model_only`）。
- 改后 `four_numbers.py --md`：见 §三（公式级 0/262、模型级 5/262）。
- 三条负例：见 §四（真跑，红/不计）。
- `gates`：**31/31 绿**（本批全部提交后的干净树，含证书／法源覆盖）。
- `lawcov`：绿（`uncovered_total: 0`，34 个提交零缺口，HEAD `84bd90bd`）。
- 细粒度提交：`a5730a07`（链接件）→ `0091102e`（四数拆档）→ `3acc8945`（环境指引）
  → `7ac77b9b`（本报告）→ `84bd90bd`（报告入册后 AGENTS 重渲）。

## 七、残余面（诚实点名，不在本批解决）

1. 机器只保证「说的是同一条公式、同一个定理、同一句语句」；符号映射的**语义正确性**
   仍靠链接件的评审与签核。链接件住法源面 `core/law/axioms/links/`，改它随签核走。
2. 模型级计数按证书声明（不重复跑 Lean；证书门另判绿）。它回答「有几条定理名＋证明」，
   不回答「证明是否真的对上某个语义」。
3. 运行时细化（runtime 代码符合 Lean 模型）仍未做；本批不为任何一条证书声称运行时符合性。
4. 要把某条从模型级升公式级，需补链接件并过签核；CONV-01 是最先该补的一条。
