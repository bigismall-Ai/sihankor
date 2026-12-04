/-
  NPL-07 疑似（公式级定理，B1 批 2026-12-04）。

  公式：suspect(i, j) ⟺ sig(i) = sig(j) ∧ ¬dup(i, j)
  定义出处：suspect 的定义即「同口却判不了重」（模型书 NPL-07）；dup／sig 见
  core/law/axioms/models/nameplate.lean。
  证明边界：定义式定理（Iff.rfl）；证的是本模型下的定义同义，不新增保证。
-/
set_option autoImplicit false

theorem F_NPL_07 (i j : SId) :
    suspect i j ↔ sig i = sig j ∧ ¬ dup i j := Iff.rfl

#print axioms F_NPL_07
