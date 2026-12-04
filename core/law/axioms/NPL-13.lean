/-
  NPL-13 退人（公式级定理，B1 批 2026-12-04）。

  公式：needs_human(i) ⟺ ¬auto(spec(i))
  定义出处：needs_human 的定义取「自动判不了＝读不懂 ∨ 没挂门」的直接读法
  （模型书 NPL-13 的 gloss「自动判不了的，交人」＋ NPL-12 的两条件），
  auto／parseable／gate 见 core/law/axioms/models/nameplate.lean。

  证明边界：本条不是 Iff.rfl——needs_human 定义成析取（¬parseable ∨ gate = none），
  定理要的却是 ¬auto 的合取否定，两者相等是德摩根式的命题推理（按 canon 与 gate
  的可判定等值分支，无经典公理）。#print axioms 应为空。
-/
set_option autoImplicit false

theorem F_NPL_13 (i : SId) : needs_human i ↔ ¬ auto (spec i) := by
  unfold needs_human auto
  constructor
  · rintro (h | h)
    · intro ⟨hp, _⟩; exact h hp
    · intro ⟨_, hg⟩; exact hg h
  · intro h
    by_cases hp : canon (spec i) = nil
    · left; intro hh; exact hh hp
    · by_cases hg : gate (spec i) = (none : SClaim)
      · right; exact hg
      · exfalso; exact h ⟨hp, hg⟩

#print axioms F_NPL_13
