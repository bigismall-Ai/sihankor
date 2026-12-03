/-
  自动生成：py/lean_sketch.py（勿手改）｜书：session-convergence｜公式 7 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SId SRef STrace : Type  —— sorts.toml 里 params=0 的不透明种类
    （∈／⊆／Σ／∪ 不立公理桩：一律译成 Lean 核心的真运算——
      ∈ 用 List.Mem，⊆ 展开成 ∀-包含，Σ 用 List.foldr，∪ 用 List.append；
      ∩ 要可判等、核心不透明种类没有该实例，本轨不接，遇即整册退旧译法。）

  译法：call→套用；id→变量；num→Nat 字面量；∧∨¬⟺＝≠→And/Or/Not/Iff/Eq/Ne；
        →→Lean 箭头；∈→List.Mem；⊆→∀-包含；≤≥+-*/^→真运算；元组→Prod.mk；
        Σ→List.foldr；∪→List.append；有界量词→∀/∃＋成员前提；
        ∀∃→∀/∃ x : 真类型。
-/

set_option autoImplicit false

-- ── 类型层零件（core/law/sorts.toml）─────────────────────────
axiom SId : Type
axiom SRef : Type
axiom STrace : Type

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom F : SId → List SRef
axiom R : SId → Nat
axiom Tests : List SRef
axiom W_min : SId → Nat
axiom contracting : SId → Rat → Prop
axiom destructive : SId → SId → Prop
axiom dist : SId → SId → Rat
axiom finite : List SRef → Prop
axiom first_progress_rounds : STrace → List Nat
axiom fixpoint : SId → SId
axiom u_iterate : SId → Nat → SId → SId  -- 原 iterate
axiom p90 : List Nat → Nat
axiom pass_hist : SId → STrace
axiom pow : List SRef → List (List SRef)
axiom progress : SId → SId → Prop
axiom quiet : SId → Nat → Prop
axiom quiet_after : SId → SId → Nat → Prop
axiom regressed_at : SId → SId → Prop
axiom stalling : SId → Nat → Prop
axiom wf_subset : List (List SRef) → Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [CONV-01] 良基收敛
--   原文：((finite(Tests) ∧ (∀ s . F(s) ⊆ Tests)) → wf_subset(pow(Tests)))
axiom F_CONV_01 : ((And (finite Tests) (∀ s : SId, (∀ sub1 : SRef, (sub1 ∈ (F s) → sub1 ∈ Tests)))) → (wf_subset (pow Tests)))

-- [CONV-02] 真进步
--   原文：(progress(s1, s2) ⟺ (F(s2) ⊆ F(s1) ∧ F(s2) ≠ F(s1)))
axiom F_CONV_02 (s1 s2 : SId) : (Iff (progress s1 s2) (And (∀ sub1 : SRef, (sub1 ∈ (F s2) → sub1 ∈ (F s1))) (Ne (F s2) (F s1))))

-- [CONV-03] 缠斗判定
--   原文：(stalling(s, w) ⟺ (quiet(s, w) ∧ w ≥ W_min(s)))
axiom F_CONV_03 (s : SId) (w : Nat) : (Iff (stalling s w) (And (quiet s w) (w ≥ (W_min s))))

-- [CONV-04] 回退两型
--   原文：(destructive(s, i) ⟺ (regressed_at(s, i) ∧ quiet_after(s, i, R(s))))
axiom F_CONV_04 (s i : SId) : (Iff (destructive s i) (And (regressed_at s i) (quiet_after s i (R s))))

-- [CONV-05] 缠斗窗派生
--   原文：(W_min(q) = p90(first_progress_rounds(pass_hist(q))))
axiom F_CONV_05 (q : SId) : (Eq (W_min q) (p90 (first_progress_rounds (pass_hist q))))

-- [CONV-06] 回退窗派生
--   原文：(R(q) = W_min(q))
axiom F_CONV_06 (q : SId) : (Eq (R q) (W_min q))

-- [CONV-07] 收敛率
--   原文：(contracting(T, λ) ∧ (0 ≤ λ) ∧ (λ < 1) → (∀ ε . (ε > 0) → ∃ N . ∀ n . (n ≥ N) → dist(iterate(T, n, s), fixpoint(T)) < ε))
axiom F_CONV_07 (T : SId) (lam : Rat) (s : SId) : ((And (And (contracting T lam) (0 ≤ lam)) (lam < 1)) → (∀ ε : Rat, ((ε > 0) → (∃ N : Nat, (∀ n : Nat, ((n ≥ N) → ((dist (u_iterate T n s) (fixpoint T)) < ε)))))))
