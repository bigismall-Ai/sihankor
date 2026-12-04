/-
  NPL-12 可自动（公式级定理，B1 批 2026-12-04）。

  公式：auto(s) ⟺ parseable(s) ∧ gate(s) ≠ none
  定义出处：auto 的定义即「读得懂、挂了门才敢自动判」（模型书 NPL-12）；
  parseable／gate／none 见 core/law/axioms/models/nameplate.lean。
  证明边界：定义式定理（Iff.rfl）；gate 的模型读法是「挂上门即出非空执法标记」，
  具体门表不在本模型。
-/
set_option autoImplicit false

theorem F_NPL_12 (s : SContent) : auto s ↔ parseable s ∧ gate s ≠ (none : SClaim) := Iff.rfl

#print axioms F_NPL_12
