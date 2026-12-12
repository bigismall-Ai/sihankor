/-
  自动生成：py/lean_sketch.py（勿手改）｜书：taskbook｜公式 6 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SId : Type  —— sorts.toml 里 params=0 的不透明种类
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

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom tb.backend_in_set : SId → Prop
axiom tb.check_ok : SId → SId → Prop
axiom tb.circuit_tripped : SId → Prop
axiom tb.close_merges : SId → Prop
axiom tb.close_ok : SId → Prop
axiom tb.declared : SId → SId
axiom tb.dispatched : SId → Prop
axiom tb.event_of : SId → SId
axiom tb.fields_of : SId → List SId
axiom tb.gate_off : SId → Prop
axiom tb.lease_ok : SId → Prop
axiom tb.lint_pass : SId → Prop
axiom tb.probe_green : SId → Prop
axiom tb.required_slots : SId → List SId
axiom tb.rerun_target_ok : SId → Prop
axiom tb.row_closed : SId → Prop
axiom tb.signal : SId → SId
axiom tb.site_free : SId → Prop
axiom tb.skeleton_ok : SId → Prop
axiom tb.slot_ok : SId → SId → Prop
axiom tb.slot_present : SId → SId → Prop
axiom tb.status_done : SId → Prop
axiom tb.status_none : SId → Prop
axiom tb.type_of : SId → SId
axiom tb.work_pass : SId → Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [TB-01] 骨架槽位闭集律
--   原文：∀ s ∈ Tb_Specs . tb.skeleton_ok(s) ⟺ (∀ k ∈ tb.required_slots(tb.type_of(s)) . tb.slot_present(s, k) ∧ tb.slot_ok(s, k))
axiom F_TB_01 (Tb_Specs : List SId) : (∀ s : SId, (s ∈ Tb_Specs → (Iff (tb.skeleton_ok s) (∀ k : SId, (k ∈ (tb.required_slots (tb.type_of s)) → (And (tb.slot_present s k) (tb.slot_ok s k)))))))

-- [TB-02] 分型认型律
--   原文：∀ s ∈ Tb_Specs . tb.type_of(s) ∈ Tb_Types ∧ (tb.declared(s) ≠ Tb_None → tb.type_of(s) = tb.declared(s)) ∧ ((tb.declared(s) = Tb_None ∧ tb.signal(s) ≠ Tb_None) → tb.type_of(s) = tb.signal(s)) ∧ ((tb.declared(s) = Tb_None ∧ tb.signal(s) = Tb_None) → tb.type_of(s) = Tb_Default)
axiom F_TB_02 (Tb_Specs Tb_Types : List SId) (Tb_None Tb_Default : SId) : (∀ s : SId, (s ∈ Tb_Specs → (And (And (And ((tb.type_of s) ∈ Tb_Types) ((Ne (tb.declared s) Tb_None) → (Eq (tb.type_of s) (tb.declared s)))) ((And (Eq (tb.declared s) Tb_None) (Ne (tb.signal s) Tb_None)) → (Eq (tb.type_of s) (tb.signal s)))) ((And (Eq (tb.declared s) Tb_None) (Eq (tb.signal s) Tb_None)) → (Eq (tb.type_of s) Tb_Default)))))

-- [TB-03] 收口只核不并律
--   原文：∀ w ∈ Tb_Sites . tb.close_ok(w) ⟺ ((∀ c ∈ Tb_Checks . tb.check_ok(w, c)) ∧ ¬ tb.close_merges(w))
axiom F_TB_03 (Tb_Sites Tb_Checks : List SId) : (∀ w : SId, (w ∈ Tb_Sites → (Iff (tb.close_ok w) (And (∀ c : SId, (c ∈ Tb_Checks → (tb.check_ok w c))) (Not (tb.close_merges w))))))

-- [TB-04] 派单前闸全过律
--   原文：∀ d ∈ Tb_Dispatches . tb.dispatched(d) ⟺ (tb.lint_pass(d) ∧ ¬ tb.circuit_tripped(d) ∧ tb.backend_in_set(d) ∧ tb.probe_green(d) ∧ tb.work_pass(d) ∧ tb.site_free(d) ∧ tb.lease_ok(d))
axiom F_TB_04 (Tb_Dispatches : List SId) : (∀ d : SId, (d ∈ Tb_Dispatches → (Iff (tb.dispatched d) (And (And (And (And (And (And (tb.lint_pass d) (Not (tb.circuit_tripped d))) (tb.backend_in_set d)) (tb.probe_green d)) (tb.work_pass d)) (tb.site_free d)) (tb.lease_ok d)))))

-- [TB-05] 运行账行闭集律
--   原文：∀ r ∈ Tb_Runs . tb.row_closed(r) ⟺ (Tb_Fields ⊆ tb.fields_of(r) ∧ tb.fields_of(r) ⊆ (Tb_Fields ∪ Tb_Optional) ∧ tb.event_of(r) ∈ Tb_Events)
axiom F_TB_05 (Tb_Runs Tb_Fields Tb_Optional Tb_Events : List SId) : (∀ r : SId, (r ∈ Tb_Runs → (Iff (tb.row_closed r) (And (And (∀ sub1 : SId, (sub1 ∈ Tb_Fields → sub1 ∈ (tb.fields_of r))) (∀ sub2 : SId, (sub2 ∈ (tb.fields_of r) → sub2 ∈ (Tb_Fields ++ Tb_Optional)))) ((tb.event_of r) ∈ Tb_Events)))))

-- [TB-06] 判重闸只派一次律
--   原文：∀ s ∈ Tb_Specs . tb.work_pass(s) ⟺ (tb.gate_off(s) ∨ tb.status_none(s) ∨ (tb.status_done(s) ∧ tb.rerun_target_ok(s)))
axiom F_TB_06 (Tb_Specs : List SId) : (∀ s : SId, (s ∈ Tb_Specs → (Iff (tb.work_pass s) (Or (Or (tb.gate_off s) (tb.status_none s)) (And (tb.status_done s) (tb.rerun_target_ok s))))))
