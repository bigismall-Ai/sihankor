/-
  CTX-28 注入槽位声明（公式级定理，U2 context 批 2026-12-04）。

  公式（core/mathematical-model/context.toml）：
    selected(s, t) → (declared_slot(s) ∧ slot_of(s) ∈ context_slots_closed)

  定义出处：core/law/axioms/models/context.lean——入选登记（Candidate）过 admitOK 闸：
  小节须 declared_slot（槽位声明标志为真）且 slot_of ∈ contextSlotOrders（逐字取
  core/law/context-slots.toml 的候选 0..20 种类序，待用户签）；admitted 只留过闸条目。

  证明：selected 给出过闸登记里有本条小节；闸是 Bool 合取，拆开即两条条件——
  结论是入选闸的后果，不是把结论写成常量或只留一支。模型边界：证的是登记闸，
  不是运行时装配器逐行一致；候选槽位口径仍待用户签。#print axioms 应为空。
-/
set_option autoImplicit false

theorem F_CTX_28 (s : SContent) (t : Nat) :
    selected s t → declared_slot s ∧ slot_of s ∈ context_slots_closed := by
  intro h
  rcases h with ⟨c, ⟨_hmem, hok⟩, rfl, _ht⟩
  unfold admitOK at hok
  rw [Bool.and_eq_true] at hok
  rcases hok with ⟨h1, h2⟩
  constructor
  · show slotDeclOf c.sec = true
    exact of_decide_eq_true h1
  · exact mem_context_slots_closed_of_order
      (hasNat_sound (slot_of c.sec) contextSlotOrders h2)

#print axioms F_CTX_28
