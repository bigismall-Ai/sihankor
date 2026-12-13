/-
  NPL-13 未进册退人（公式级定理；R40-L1b 批按 RUL device-identity-by-mount 甲第六节改式子，
  semantic_label 随改「退人」→「未进册退人」）。

  公式：needs_human(i) ⟺ ¬admit(i)
  读法变更：旧式「自动判不了就交人」按 NPL-12 的两条件读；新式与 NPL-12 同尺——
  没挂载进不了册的交人（甲 §六）。
  定义出处：needs_human 的定义即本条（模型书 NPL-13）；admit 见 models/nameplate.lean。
  证明边界：定义式定理（Iff.rfl）。
-/
set_option autoImplicit false

theorem F_NPL_13 (i : SId) : needs_human i ↔ ¬ u_admit i := Iff.rfl

#print axioms F_NPL_13
