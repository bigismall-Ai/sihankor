/-
  NPL-08 可共存（公式级定理，B1 批 2026-12-04）。

  公式：coexist(i, j) ⟺ ¬dup(i, j)
  定义出处：coexist 的定义即「没被判成同一条就能并存」（模型书 NPL-08）；
  dup 见 core/law/axioms/models/nameplate.lean。
  证明边界：定义式定理（Iff.rfl）。
-/
set_option autoImplicit false

theorem F_NPL_08 (i j : SId) : coexist i j ↔ ¬ dup i j := Iff.rfl

#print axioms F_NPL_08
