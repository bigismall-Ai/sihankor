/-
  NPL-05 三硬规则（公式级定理；R40-L1b 批按 RUL device-identity-by-mount 甲第六节改式子）。

  公式（core/mathematical-model/nameplate-registry.toml）：
    ¬admit(i) → ¬register(i) ∧ ¬auto(i)

  读法变更：旧式是「读不懂文字就退人」；新式是「没挂载（进不了册）就不登记、不自动」——
  「读不懂文字」不再单独退人（甲 §六）。

  定义出处：register（NPL-05）／auto（NPL-12）／admit 见
  core/law/axioms/models/nameplate.lean。
  证明边界：register 与 auto 在本模型都取 admit 的读法，故前提一次命中两侧。
  #print axioms 应为空（零公理）。
-/
set_option autoImplicit false

theorem F_NPL_05 (i : SId) :
    ¬ u_admit i → ¬ register i ∧ ¬ auto i := by
  intro h
  exact ⟨fun hr => h hr, fun ha => h ha⟩

#print axioms F_NPL_05
