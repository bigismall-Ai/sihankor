/-
  NPL-10 人裁（公式级定理；R40-L1b 批按 RUL device-identity-by-mount 甲第六节改读法）。

  公式：human(i, j) ⟺ ¬admit(i) ∨ ¬admit(j)（与 NPL-13 改后同值）
  读法变更：人只看「这张卡没挂载、进不了册」，不是判两张卡像不像（甲 §六）。
  定义出处：human 的定义即本条（模型书 NPL-10）；admit 见 models/nameplate.lean。
  证明边界：定义式定理（Iff.rfl）。
-/
set_option autoImplicit false

theorem F_NPL_10 (i j : SId) : human i j ↔ ¬ u_admit i ∨ ¬ u_admit j := Iff.rfl

#print axioms F_NPL_10
