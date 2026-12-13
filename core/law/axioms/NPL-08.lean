/-
  NPL-08 可共存（公式级定理；R40-L1b 批按 RUL device-identity-by-mount 甲第六节改式子）。

  公式：coexist(i, j) ⟺ admit(i) ∧ admit(j) ∧ ¬dup(i, j)
  读法变更：未挂载的对不再被「共存」放行（甲 §六）。
  定义出处：coexist 的定义即本条（模型书 NPL-08）；dup 见 models/nameplate.lean。
  证明边界：定义式定理（Iff.rfl）。
-/
set_option autoImplicit false

theorem F_NPL_08 (i j : SId) :
    coexist i j ↔ (u_admit i ∧ u_admit j) ∧ ¬ dup i j := Iff.rfl

#print axioms F_NPL_08
