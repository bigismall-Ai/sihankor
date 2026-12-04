/-
  NPL-10 人裁（公式级定理，B1 批 2026-12-04）。

  公式：human(i, j) ⟺ needs_human(i) ∨ needs_human(j)
  定义出处：human 的定义即「有一头要人看，这对就人裁」（模型书 NPL-10）；
  needs_human 见 core/law/axioms/models/nameplate.lean。
  证明边界：定义式定理（Iff.rfl）。
-/
set_option autoImplicit false

theorem F_NPL_10 (i j : SId) : human i j ↔ needs_human i ∨ needs_human j := Iff.rfl

#print axioms F_NPL_10
