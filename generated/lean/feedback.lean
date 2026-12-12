/-
  自动生成：py/lean_sketch.py（勿手改）｜书：feedback｜公式 7 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SContent SId : Type  —— sorts.toml 里 params=0 的不透明种类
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

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom fb.admissible : Prop
axiom fb.admit : SId → Prop
axiom fb.anchor_of : SId → SContent
axiom fb.bucket_ok : SId → Prop
axiom fb.candidate_only : SId → Prop
axiom fb.cap_positive : Prop
axiom fb.closed : SId → Prop
axiom fb.discarded : SId → Prop
axiom fb.enqueue_allowed : Prop
axiom fb.enqueued : SId → Prop
axiom fb.events_of : SId → List SId
axiom fb.executed : SId → Prop
axiom fb.explicit : SId → Prop
axiom fb.fact_of : SId → SId
axiom fb.fold_states : List SId → SId
axiom fb.human_sign_ok : SId → Prop
axiom fb.instrument_ok : SId → Prop
axiom fb.keys_closed : SId → Prop
axiom fb.law_anchor : SId → Prop
axiom fb.legal_event : SId → Prop
axiom fb.no_verdict_keys : Prop
axiom fb.phase : SId → SId
axiom fb.predecessors_of : SId → List SId
axiom fb.prev_kind_of : SId → SId
axiom fb.promoted : SId → Prop
axiom fb.quote_present : SContent → Prop
axiom fb.review_ok : SId → Prop
axiom fb.ruling_signed : SId → Prop
axiom fb.three_needles : Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [FBP-01] 三针准入律
--   原文：∀ x ∈ fb_Items . fb.admit(x) ⟺ (fb.law_anchor(x) ∧ fb.instrument_ok(x) ∧ fb.review_ok(x))
axiom F_FBP_01 (fb_Items : List SId) : (∀ x : SId, (x ∈ fb_Items → (Iff (fb.admit x) (And (And (fb.law_anchor x) (fb.instrument_ok x)) (fb.review_ok x)))))

-- [FBP-02] 只追加有界律
--   原文：fb.enqueue_allowed ⟺ ((∀ x ∈ fb_Items . fb.enqueued(x) → fb.keys_closed(x)) ∧ fb.cap_positive)
axiom F_FBP_02 (fb_Items : List SId) : (Iff fb.enqueue_allowed (And (∀ x : SId, (x ∈ fb_Items → ((fb.enqueued x) → (fb.keys_closed x)))) fb.cap_positive))

-- [FBP-03] 事件序迁移律
--   原文：∀ e ∈ fb_Events . fb.legal_event(e) ⟺ (fb.prev_kind_of(e) ∈ fb.predecessors_of(e))
axiom F_FBP_03 (fb_Events : List SId) : (∀ e : SId, (e ∈ fb_Events → (Iff (fb.legal_event e) ((fb.prev_kind_of e) ∈ (fb.predecessors_of e)))))

-- [FBP-04] 人签面律
--   原文：∀ x ∈ fb_Items . fb.human_sign_ok(x) ⟺ (((fb.promoted(x) ∨ fb.discarded(x)) → fb.candidate_only(x)) ∧ (fb.executed(x) → fb.ruling_signed(x)))
axiom F_FBP_04 (fb_Items : List SId) : (∀ x : SId, (x ∈ fb_Items → (Iff (fb.human_sign_ok x) (And ((Or (fb.promoted x) (fb.discarded x)) → (fb.candidate_only x)) ((fb.executed x) → (fb.ruling_signed x))))))

-- [FBP-05] 现势投影律
--   原文：∀ x ∈ fb_Items . (fb.phase(x) = fb.fold_states(fb.events_of(x)) ∧ fb.bucket_ok(x))
axiom F_FBP_05 (fb_Items : List SId) : (∀ x : SId, (x ∈ fb_Items → (And (Eq (fb.phase x) (fb.fold_states (fb.events_of x))) (fb.bucket_ok x))))

-- [FBP-06] 对表闭账律
--   原文：∀ x ∈ fb_Items . fb.closed(x) ⟺ (fb.explicit(fb.fact_of(x)) ∧ fb.quote_present(fb.anchor_of(x)))
axiom F_FBP_06 (fb_Items : List SId) : (∀ x : SId, (x ∈ fb_Items → (Iff (fb.closed x) (And (fb.explicit (fb.fact_of x)) (fb.quote_present (fb.anchor_of x))))))

-- [FBP-07] 政策件准入律
--   原文：fb.admissible ⟺ (fb.no_verdict_keys ∧ fb.three_needles ∧ fb.cap_positive)
axiom F_FBP_07 : (Iff fb.admissible (And (And fb.no_verdict_keys fb.three_needles) fb.cap_positive))
