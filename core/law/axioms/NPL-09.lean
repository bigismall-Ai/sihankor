/-
  NPL-09 合并即判重（公式级定理，B1 批 2026-12-04）。

  公式：merge(i, j) ⟺ dup(i, j)
  定义出处：merge 的定义即「判重就并成一条」（模型书 NPL-09）；
  dup 见 core/law/axioms/models/nameplate.lean。
  证明边界：定义式定理（Iff.rfl）。
-/
set_option autoImplicit false

theorem F_NPL_09 (i j : SId) : merge i j ↔ dup i j := Iff.rfl

#print axioms F_NPL_09
