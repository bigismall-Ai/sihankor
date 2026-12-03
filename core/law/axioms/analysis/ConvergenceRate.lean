/-
================================================================================
ConvergenceRate.lean — 良基收敛（CONV-01）：Lean 4 + mathlib 机器检查证明
================================================================================

档位：分析档（analysis tier）。住 core/law/axioms/analysis/，可引 mathlib，
只进 CI，不进运行时（承 core/law/rulings/lean-semantic-tier.md §二③ 与
CERTIFICATE-SCHEMA.md）。

对应公式：core/mathematical-model/session-convergence.toml

    fact_id    = "CONV-01"
    expression = "((finite(Tests) ∧ (∀ s . F(s) ⊆ Tests)) → wf_subset(pow(Tests)))"
    口径       = 验证目标全集有限且失败集不越界，包含序就良基——下降链必终止。

证了什么（大白话，逻辑符号对照：∀ 对所有／∃ 存在／⊆ 包含于／⊂ 严格包含）：

  设 Tests 是一个有限集（验证目标全集），F 把每个会话状态映到一个失败集，
  且每个失败集都落在 Tests 里。则：

  定理 1（公式原句的字面形式）：
      wf_subset(𝒫 Tests) —— Tests 的幂集上，「严格包含」关系是良基的。
      即不存在无限严格下降链 T₀ ⊋ T₁ ⊋ T₂ ⊋ …（包含序良基，下降链必终止）。

  定理 2（轨迹形式，把「∀s. F(s) ⊆ Tests」真正用上）：
      在状态类型 State 上，按 F 的严格反包含关系
          s₁ ≺ s₂  ⟺  F(s₁) ⊂ F(s₂)
      也是良基的——任何「失败集严格变小」的会话轨迹都不可能无限长。

口径与边界（引用时必照抄）：

  * `finite(Tests)` 形式化为 `Tests.Finite`（mathlib 的 `Set.Finite`）；
  * `pow(Tests)` 形式化为 `Set.powerset Tests`（`𝒫 Tests`）；
  * `wf_subset` 形式化为「在该集合上、以严格包含 `(· ⊂ ·)` 为关系的
    `WellFoundedOn`」——本文件用 `wf_subset` 定义把它钉住；
  * 本条不假设 Tests 非空；空集幂集（只有空集一个元素）上严格包含为空关系，
    良基平凡成立；
  * 本条不涉及 F 的具体计算，也不假设 F 单值以外的性质；F 可以是任意函数。
  * 证明不重证良基性本身：`Tests.Finite → (𝒫 Tests).Finite` 用 mathlib 的
    `Set.Finite.powerset`；有限集上任意关系良基用 `Set.Finite.wellFoundedOn`；
    轨迹形式经 `Set.wellFoundedOn_range` 从值域拉回到状态索引。

边界：

  * 本条只覆盖「有限目标集上的严格反包含」这一支；不覆盖无限目标集
    （那时严格包含不必良基，例如 ℕ 的余有限集链），也不覆盖非严格下降
    （⊆ 不严格时可有自环，不终止）。
  * 分析档只进 CI：本文件不得被核心档（core/law/axioms/*.lean）import，
    亦不得被任何运行时路径调用（lean/analysis/check_isolation.py 机械扫）。

校验命令（单命令直跑，仓根执行）：
    lake --dir lean/analysis env lean core/law/axioms/analysis/ConvergenceRate.lean
通过标准：退出码 0、无 error；文件末尾 `#print axioms` 的 info 输出属正常。
================================================================================
-/

import Mathlib.Data.Set.Finite.Powerset
import Mathlib.Order.WellFoundedSet

namespace Analysis

open Set

/-- `wf_subset S`：集合族 S 上以严格包含 `(· ⊂ ·)` 为关系的良基性。 -/
def wf_subset {α : Type*} (S : Set (Set α)) : Prop :=
  S.WellFoundedOn (· ⊂ ·)

/-- CONV-01（公式原句的字面形式）：目标全集有限、失败集不越界，
    则幂集上的严格包含序良基——下降链必终止。

    注：原句前提里的 `∀ s . F(s) ⊆ Tests` 对字面结论不是必需的
    （幂集良基只依赖 Tests 有限）；它真正起作用的是下面的轨迹形式。 -/
theorem conv01 {α State : Type*} {Tests : Set α}
    (hfin : Tests.Finite) (F : State → Set α)
    (_hsub : ∀ s, F s ⊆ Tests) :
    wf_subset (Set.powerset Tests) :=
  hfin.powerset.wellFoundedOn

/-- CONV-01 的轨迹形式：把「失败集不越界」用上，得到状态轨迹上的良基性。

    任何按「失败集严格变小」推进的会话轨迹都不可能无限长。 -/
theorem conv01_descent_wellFounded {α State : Type*} {Tests : Set α}
    (hfin : Tests.Finite) (F : State → Set α) (hsub : ∀ s, F s ⊆ Tests) :
    WellFounded (fun s₁ s₂ : State => F s₁ ⊂ F s₂) := by
  have hrange : (Set.range F).WellFoundedOn (· ⊂ ·) :=
    hfin.powerset.wellFoundedOn.subset (by
      rintro _ ⟨s, rfl⟩
      exact hsub s)
  exact Set.wellFoundedOn_range.1 hrange

#print axioms Analysis.conv01
#print axioms Analysis.conv01_descent_wellFounded

end Analysis
