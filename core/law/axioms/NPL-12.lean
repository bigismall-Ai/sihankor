/-
  NPL-12 可自动（公式级定理；R40-L1b 批按 RUL device-identity-by-mount 甲第六节改式子）。

  公式：auto(i) ⟺ admit(i)
  读法变更：旧式「读得懂 ∧ 挂了门」的 gate 恒真桩退役（甲 §六）；进得了册才敢自动判。
  定义出处：auto 的定义即本条（模型书 NPL-12）；admit 见 models/nameplate.lean。
  证明边界：定义式定理（Iff.rfl）。
-/
set_option autoImplicit false

theorem F_NPL_12 (i : SId) : auto i ↔ u_admit i := Iff.rfl

#print axioms F_NPL_12
