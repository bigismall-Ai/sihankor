/-
  自动生成：py/lean_sketch.py（勿手改）｜书：evolution-control｜公式 8 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SContent SId SVerdict : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom SContent : Type
axiom SId : Type
axiom SVerdict : Type

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom abs : Rat → Rat
axiom act : SId → Prop
axiom baseline : SId → Rat
axiom coalesce : List SContent → Prop
axiom compare : SContent → SContent → SVerdict
axiom conflict : SContent → Prop
axiom deadline : SId → Nat
axiom deliver : SContent → Prop
axiom dispatch : SContent → Prop
axiom due : SId → Nat → Prop
axiom emit_event : SId → Prop
axiom fingerprint : SContent → Rat
axiom frozen_fingerprint : SId → Rat
axiom hash : SContent → SContent
axiom human_signed : SId → Prop
axiom idem : SContent → Prod SId (Prod SContent SContent)
axiom key : SContent → SContent
axiom law_source : SId → SContent
axiom lesion : SId → Nat → Prop
axiom u_measure : Nat → Rat  -- 原 measure
axiom new_fact : SId → Nat → Prop
axiom now : Nat → Nat
axiom pre_approval_ports : List SId
axiom replay : SContent → Prop
axiom reversible : SId → Prop
axiom scope : SContent → SId
axiom settled : SContent → Prop
axiom size : List SContent → Nat
axiom start_run : SId → Prop
axiom timer_fire : SId → Prop
axiom verdict_of : SId → SVerdict
axiom wake : List SContent → Nat
axiom watch_fire : SId → Nat → Prop
axiom zero_action : Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [EVC-01] 误差律
--   原文：lesion(m, t) ⟺ abs(measure(t) - baseline(m)) > δ
axiom F_EVC_01 (m : SId) (t : Nat) (δ : Rat) : (Iff (lesion m t) ((abs ((u_measure t) - (baseline m))) > δ))

-- [EVC-02] 死区律
--   原文：abs(measure(t) - baseline(m)) ≤ δ → zero_action
axiom F_EVC_02 (t : Nat) (m : SId) (δ : Rat) : (((abs ((u_measure t) - (baseline m))) ≤ δ) → zero_action)

-- [EVC-03] 执行律
--   原文：act(a) ⟺ (∃ m . ∃ t . lesion(m, t)) ∧ a ∈ capacity ∧ (reversible(a) ∨ a ∈ pre_approval_ports)
axiom F_EVC_03 (a : SId) (capacity : List SId) : (Iff (act a) (And (And (∃ m : SId, (∃ t : Nat, (lesion m t))) (a ∈ capacity)) (Or (reversible a) (a ∈ pre_approval_ports))))

-- [EVC-04] 回测律
--   原文：verdict_of(v) = compare(post, frozen_expectation)
axiom F_EVC_04 (v : SId) (post frozen_expectation : SContent) : (Eq (verdict_of v) (compare post frozen_expectation))

-- [EVC-05] 基线锚律
--   原文：baseline(m) = fingerprint(law_source(m)) ∧ (fingerprint(law_source(m)) ≠ frozen_fingerprint(m) → human_signed(m))
axiom F_EVC_05 (m : SId) : (And (Eq (baseline m) (fingerprint (law_source m))) ((Ne (fingerprint (law_source m)) (frozen_fingerprint m)) → (human_signed m)))

-- [EVC-06] 定时律
--   原文：timer_fire(t) → emit_event(t) ∧ ¬ start_run(t)
axiom F_EVC_06 (t : SId) : ((timer_fire t) → (And (emit_event t) (Not (start_run t))))

-- [EVC-07] 到达律
--   原文：(watch_fire(a, t) → (new_fact(a, t) ∧ emit_event(a) ∧ ¬ start_run(a))) ∧ (coalesce(B) ⟺ (size(B) ≥ 1 ∧ wake(B) = 1))
axiom F_EVC_07 (a : SId) (t : Nat) (B : List SContent) : (And ((watch_fire a t) → (And (And (new_fact a t) (emit_event a)) (Not (start_run a)))) (Iff (coalesce B) (And ((size B) ≥ 1) (Eq (wake B) 1))))

-- [EVC-08] 到期律
--   原文：(due(x, t) ⟺ now(t) ≥ deadline(x)) ∧ (due(x, t) → (emit_event(x) ∧ ¬ start_run(x))) ∧ (deliver(a) ⟺ (idem(a) = (scope(a), key(a), hash(a)) ∧ (settled(a) → (replay(a) ∨ conflict(a))) ∧ (¬ settled(a) → dispatch(a))))
axiom F_EVC_08 (x : SId) (t : Nat) (a : SContent) : (And (And (Iff (due x t) ((now t) ≥ (deadline x))) ((due x t) → (And (emit_event x) (Not (start_run x))))) (Iff (deliver a) (And (And (Eq (idem a) (Prod.mk (scope a) (Prod.mk (key a) (hash a)))) ((settled a) → (Or (replay a) (conflict a)))) ((Not (settled a)) → (dispatch a)))))
