# T7 公式级定理批 · report

> 轨道：sihankor「T7 公式级定理」
> 工作树：`sihankor-wt-t7-proofs`（分支 `analysis/formula-proofs`，基底 master `01c6742`）
> 日期：2026-12-03
> 结论先行：三条选定条文全部证成并挂证；`four-numbers` 的「公式级有定理」由 **1/255 变为 4/255**。其中 CONV-01 证书门绿；BLOB-01／TID-06 的证书条目按用户令写核心档，当前证书 schema 只认 `analysis/` 前缀，**这两条卡在 schema（证明本体全绿）**，待 T2 扩 schema。

## 一、这事为什么开始

四数表第四个数的现状是 **1/255**：255 条公式里只有 CONV-07 有机器定理（分析档 Banach 压缩迭代）。本批目标是从 14 本模型书里挑 3 条关键条文，把陈述形式化并证出来，使第四个数变成 4/255。

## 二、干了什么（三条）

| 条文 | 原句（逐字） | 证明文件 | 定理名 | 档位 | 依赖 |
|---|---|---|---|---|---|
| **BLOB-01** 往返恒等 | `∀ b . get(put(b)) = b` | `core/law/axioms/BLOB-01.lean` | `Blobstore.blob01_roundtrip` | 核心档（零 import） | `propext` |
| **TID-06** 全成或全退 | `(closed.test(x) → Tide(x) = commit(x)) ∧ (¬closed.test(x) → Tide(x) = rollback(x))` | `core/law/axioms/TID-06.lean` | `TideAtomicity.tid06_all_or_nothing` | 核心档（零 import） | `propext` |
| **CONV-01** 良基收敛 | `((finite(Tests) ∧ (∀ s . F(s) ⊆ Tests)) → wf_subset(pow(Tests)))` | `core/law/axioms/analysis/ConvergenceRate.lean` | `Analysis.conv01` | 分析档（引 mathlib） | `propext, Classical.choice, Quot.sound` |

档位按「依赖」判（用户 2026-12-03 令）：零 import 的两条放核心档；引 mathlib `WellFoundedOn` 的一条放分析档。条文原句一字未改，未走内容类证据签。

### BLOB-01 证了什么

在「按内容地址只追加、读取取最近一次写入」的存储语义下：任意初始存储 `s`、任意字节串 `b`，

```
get (addr b) (put addr b s) = some b
```

证明对存储列表做结构归纳（`get_append_singleton`）：尾部新写的记录必被先读到，旧记录不遮蔽。原句里 `put` 的「当前存储」是隐含上下文，形式化时显式化为参数——这对任意初始存储都成立，比原句更强，不是更弱。往返恒等不需要哈希无碰撞；单射性属 BLOB-02，不在本条。

### TID-06 证了什么（口径写死）

**① 这是「显式操作语义」下的证明，不是运行时实现：**

```
Tide(x) := if closed.test(x) then commit(x) else rollback(x)
```

这是本条公式的语义模型（数学上的定义），不是从 runtime 代码抽取的模型。

**② 它证明的是「该语义下全成或全退」；它不证明 runtime 代码符合该语义。** 运行时符合性由 `runtime-tests` 门另行执法，与本证书互不代替。本证书把 TID-06 钉成机器可验的语义命题，不把 `runtime/…/engine.py` 的行为冒充成已证事实。

在该语义下证成三件：
- `tid06_all_or_nothing`：合拢 → 落 commit；不合拢 → 落 rollback（公式原句两头）；
- `tid06_iff`：再加 `commit ≠ rollback`，两头互斥且可判定（强形式）；
- `tid06_no_third`：Tide 只有 commit／rollback 两个可能值，没有第三态。

### CONV-01 证了什么

`Tests` 有限、每个失败集 `F(s)` 都落在 `Tests` 内，则：

- `conv01`（公式原句的字面形式）：`wf_subset (Set.powerset Tests)`，其中 `wf_subset S := S.WellFoundedOn (· ⊂ ·)`——幂集上严格包含序良基，下降链必终止；
- `conv01_descent_wellFounded`（轨迹形式，把 `∀s. F(s) ⊆ Tests` 真正用上）：状态轨迹按 `F(s₁) ⊂ F(s₂)` 也良基——任何「失败集严格变小」的会话轨迹都不可能无限长。

证明全部复用 mathlib 现成件：`Set.Finite.powerset`、`Set.Finite.wellFoundedOn`、`Set.wellFoundedOn_range`，不重证良基性本身。边界：不覆盖无限目标集（那时严格包含不必良基），也不覆盖非严格 `⊆`（有自环，不终止）。

## 三、试证伪记录（先证伪，再证）

三条都先拿有限模型找「前提真、结论假」的反例；在**各自的目标语义**下未找到原句反例，因此没有收窄或改写条文。找到的是两处「读法边界」，已写进证明文件的口径：

1. **BLOB-01**：见证负例 `C-BLOB-01-b` 就是「取回来变成 b2」——压缩／改写字节即破。若把存储读成「同址可覆盖成不同内容」，往返恒等不成立；目标语义（内容寻址、只追加、后写优先）下成立。这条是**对实现的要求**，不是对任意 `put/get` 函数的全称定理。
2. **CONV-01**：若把 `wf_subset` 读成**非严格**包含 `⊆`，`∅ ⊆ ∅` 自环，单元素目标集上就不良基——反例成立。故形式化取**严格包含** `⊂`；这也是 gloss「下降链必终止」唯一说得通的读法。另：去掉 `finite(Tests)`，`ℕ` 上的余有限集链严格下降不止，结论失败——有限性前提是承重的，不是装饰。
3. **TID-06**：见证负例 `TT-18`（合拢却判退）与 `TT-18N`（没合拢就全退）分别打两头；若允许 Tide 取第三值，公式也假。目标语义把 Tide 钉成二选一，故成立。

**没有任何条文原句被证伪。** 两处读法边界是对未定义谓词（`wf_subset`）与隐含状态（`put` 的当前存储）的口径澄清，不是改句子。

## 四、门禁读数（只跑定点门，未跑全量 gates）

| 门 | 读数 |
|---|---|
| `py/witness.py` | 699 条夹具，728/728 项通过（绿） |
| `py/derive_check.py` | 195 条推导边，红 0，已判定 195，判不了 0（绿） |
| `py/certificates.py` | 10 张证书（公理 6＋公式级 4），8 绿；**红 2＝BLOB-01／TID-06，唯一红格是 `tier_analysis=False`**；证明失败 0／环境缺件 0／未跑 0／axioms 未解析 0／sorry 0 |
| `py/four_numbers.py` | 形状 255/255；双向见证 255/255；推导边 195 红 0；**公式级有定理 4/255** |
| `lean/analysis/check_isolation.py` | 包外 22 件／包内 3 件，违例 0（绿） |
| `lake --dir lean/analysis build` | 1723 jobs，成功（绿） |

### schema 待扩（如实报卡点）

`py/certificates.py` 的 `certificate_tier()` 只按 `proof` 路径前缀判档；`check_formula_one()` 要求 `tier == "analysis"`。因此核心档路径的公式级证书必红。BLOB-01／TID-06 的条目里**除 `tier_analysis` 外全部为 True**：

```
proof_exists=True, hash_matches=True, theorem_exists=True,
check_ok=True, check_status=ok, axioms_parsed=True, tier_analysis=False
```

按用户令：**没有把证明挪进 analysis/，没有改 schema**；条目照 `tier = "core"` 写入，并在两本模型书里就地注明「schema 待扩（T2 补）」。`four_numbers` 直接读证书条目的 `fact_id`，所以已计 4/255；但证书门要在 T2 扩档后才可能全绿。**在 schema 扩之前，4/255 只能读作「4 条有证书条目」，不能读作「4 条证书门全绿」。**

## 五、提交

```
4c597cb feat: T7 定理入册——BLOB-01 往返恒等（核心档零依赖）
357cfcf feat: T7 定理入册——TID-06 全成或全退（核心档零依赖·显式语义）
909a8c1 feat: T7 定理入册——CONV-01 良基收敛（分析档·mathlib 良基）
00b94c1 chore: 证明依赖账续鲜——T7 三定理的 #print axioms 入账
```

未 merge、未 push。`close` 与全量 gates 按令留给编排统一跑；届时 close 用 `--base master`（`taskbook close` 本身不合并）。

## 六、下一步

1. **T2 扩 schema**：让公式级证书接受 `tier = "core"`（或按 proof 路径前缀分「core／analysis」两档并分别校验），扩完重跑 `py/certificates.py`，预期 10/10 绿。
2. **编排统一跑全量 gates**：本批只跑了三道定点门＋隔离闸＋`lake build`。
3. 若后续要把「证书门全绿」作为四数表第四位的口径，需在 `four_numbers` 里补一条「证书条目是否过门」的读数，否则 4/255 会先于门禁变绿。
