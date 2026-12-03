/-
================================================================================
TID-06.lean — 全成或全退：Lean 4 机器检查证明（核心档，零 import）
================================================================================

对应公式：core/mathematical-model/tide-transaction.toml

    fact_id    = "TID-06"
    expression = "(closed.test(x) → Tide(x) = commit(x)) ∧
                  (¬closed.test(x) → Tide(x) = rollback(x))"
    口径       = 合拢才落账，不合拢全退。

【口径写死（用户 2026-12-03 令，报告须逐字照抄）】

  ① 本证明是「显式操作语义」下的证明，不是运行时实现：
        Tide(x) := if closed.test(x) then commit(x) else rollback(x)
     这是本条公式的语义模型（数学上的定义），不是 runtime 代码的抽取。
  ② 它证明的是「该语义下全成或全退」；它不证明 runtime 代码符合该语义。
     运行时符合性由 runtime-tests 门另行执法，与本证书互不代替。
     换句话说：本证书把 TID-06 钉成机器可验的语义命题，不把
     runtime／engine.py 的行为冒充成已证事实。

结论先行（大白话）：

  在「合拢就落 commit、不合拢就落 rollback」的语义下：
    * 合拢必然落 commit（第一头）；
    * 不合拢必然落 rollback（第二头）；
    * 再加 commit ≠ rollback，则两头互斥（强形式：Tide=commit ↔ 合拢）；
    * 且 Tide 只有这两个可能值，没有第三态（全成或全退，不是全成或半退）。

依赖与校验：仅 Lean 4 核心库（Init），零 import、不用 mathlib、不用 lake。
    校验命令（单命令直跑，不落盘产物）：  lean core/law/axioms/TID-06.lean
    通过标准：退出码 0、无 error（末尾 #print axioms 的 info 输出属正常）。
================================================================================
-/

namespace TideAtomicity

/-- 一潮的两种终局：落账（commit）或全退（rollback）——闭集，无第三态。 -/
inductive Outcome where
  | commit
  | rollback
  deriving DecidableEq

/-- 闭合三条件（TID-05 的定义，作为本条的语义前置）：
    配对、指纹对得上、重算全过。 -/
def closedTest {Tx : Type} (paired hashOk passAll : Tx → Prop) (x : Tx) : Prop :=
  paired x ∧ hashOk x ∧ passAll x

/-- TID-06 的显式操作语义：合拢落 commit，不合拢落 rollback。 -/
def Tide {Tx : Type} (commit rollback : Tx → Outcome)
    (ct : Tx → Prop) [DecidablePred ct] (x : Tx) : Outcome :=
  if ct x then commit x else rollback x

/-- TID-06（主定理，公式原句的两头）：
    合拢 → 落 commit；不合拢 → 落 rollback。 -/
theorem tid06_all_or_nothing {Tx : Type} (commit rollback : Tx → Outcome)
    (ct : Tx → Prop) [DecidablePred ct] (x : Tx) :
    (ct x → Tide commit rollback ct x = commit x) ∧
    (¬ ct x → Tide commit rollback ct x = rollback x) := by
  constructor
  · intro h
    simp [Tide, h]
  · intro h
    simp [Tide, h]

/-- 强形式（互斥且判定）：在 commit ≠ rollback 的前提下，
    Tide=commit 当且仅当合拢，Tide=rollback 当且仅当不合拢。
    这把「全成或全退」从两条单向蕴含加强为两端互斥的判定。 -/
theorem tid06_iff {Tx : Type} (commit rollback : Tx → Outcome)
    (ct : Tx → Prop) [DecidablePred ct]
    (hne : ∀ x, commit x ≠ rollback x) (x : Tx) :
    (Tide commit rollback ct x = commit x ↔ ct x) ∧
    (Tide commit rollback ct x = rollback x ↔ ¬ ct x) := by
  by_cases h : ct x
  · have ht : Tide commit rollback ct x = commit x := by simp [Tide, h]
    have hr : ¬ (Tide commit rollback ct x = rollback x) := by
      rw [ht]
      exact hne x
    exact ⟨⟨fun _ => h, fun _ => ht⟩,
           ⟨fun hr' => absurd hr' hr, fun hn => absurd h hn⟩⟩
  · have hr : Tide commit rollback ct x = rollback x := by simp [Tide, h]
    have ht : ¬ (Tide commit rollback ct x = commit x) := by
      rw [hr]
      exact fun hh => hne x hh.symm
    exact ⟨⟨fun hh => absurd hh ht, fun hc => absurd hc h⟩,
           ⟨fun _ => h, fun _ => hr⟩⟩

/-- 无第三态：Tide 的取值只可能是 commit 或 rollback。
    「全成或全退」不是「全成或半退或别的什么」。 -/
theorem tid06_no_third {Tx : Type} (commit rollback : Tx → Outcome)
    (ct : Tx → Prop) [DecidablePred ct] (x : Tx) :
    Tide commit rollback ct x = commit x ∨
    Tide commit rollback ct x = rollback x := by
  by_cases h : ct x
  · exact Or.inl (by simp [Tide, h])
  · exact Or.inr (by simp [Tide, h])

#print axioms TideAtomicity.tid06_all_or_nothing
#print axioms TideAtomicity.tid06_iff
#print axioms TideAtomicity.tid06_no_third

end TideAtomicity
