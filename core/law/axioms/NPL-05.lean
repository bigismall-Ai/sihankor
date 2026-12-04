/-
  NPL-05 三硬规则（公式级定理，B1 批 2026-12-04；令外白捡一条）。

  公式：¬parseable(spec(i)) → needs_human(i) ∧ ¬auto(spec(i))
  定义出处：needs_human 是「读不懂 ∨ 没挂门」（NPL-13 的读法），auto 是
  「读得懂 ∧ 挂门」（NPL-12）；见 core/law/axioms/models/nameplate.lean。
  证明边界：本条不是定义式定理——needs_human 与 auto 分别定义成析取与合取，
  由 ¬parseable 推出两侧要各走一步（左支直接命中，右侧由合取消去）。#print axioms 为空。
-/
set_option autoImplicit false

theorem F_NPL_05 (i : SId) :
    ¬ parseable (spec i) → needs_human i ∧ ¬ auto (spec i) := by
  intro h
  constructor
  · left; exact h
  · intro ha; exact h ha.1

#print axioms F_NPL_05
