/-
  NPL-11 可解析（公式级定理，B1 批 2026-12-04）。

  公式：parseable(x) ⟺ canon(x) ≠ nil
  定义出处：parseable 的定义即「算得出规范形就算能解析」（模型书 NPL-11）；
  canon／nil 见 core/law/axioms/models/nameplate.lean（canon＝去首尾空白的最小读法）。
  证明边界：定义式定理（Iff.rfl）；canon 的具体算法不外推为运行时 canon。
-/
set_option autoImplicit false

theorem F_NPL_11 (x : SContent) : parseable x ↔ canon x ≠ nil := Iff.rfl

#print axioms F_NPL_11
