/-
  NPL-14 存下来的（公式级定理，B1 批 2026-12-04）。

  公式：stored(r) ⟺ r ∈ Registry
  定义出处：stored 的定义即「在册落定的东西才算存下来」（模型书 NPL-14）；
  Registry 见 core/law/axioms/models/nameplate.lean（成员是运行时状态，模型取固定表）。
  证明边界：定义式定理（Iff.rfl）；证「存下来 ⟺ 在册」这条关系，不证某条真在册。
-/
set_option autoImplicit false

theorem F_NPL_14 (r : SId) : stored r ↔ r ∈ Registry := Iff.rfl

#print axioms F_NPL_14
