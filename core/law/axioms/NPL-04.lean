/-
  NPL-04 合法共存（公式级定理，S1 两条公式补条件批 2026-12-04）。

  公式（core/mathematical-model/nameplate-registry.toml）：
    sig(i) = sig(j) ∧ canon(spec(i)) ≠ canon(spec(j)) → coexist(i, j)

  补条件依据：NPL-02 的判重用的是 `canon(spec(i)) = canon(spec(j))`，NPL-08 的
  可共存是 `coexist(i, j) ⟺ ¬dup(i, j)`；原式把右侧条件写成 `spec` 原文不等，
  与这两条打架（`' a'` 与 `'a'` 原文不同、规范形相同）。本批只把默认前提说全：
  规格身份按规范形比，不按原文逐字比。

  定义出处：coexist 即「没被判成同一条」（NPL-08），dup 即「同口同规格」
  （NPL-02）；见 core/law/axioms/models/nameplate.lean 的 def dup／def coexist。
  证明边界：本条是**定义式定理**——前提给出 sig 相等且规范形不等，结论按
  coexist／dup 展开即「不是（sig 相等且规范形相等）」，第二合取当场否掉。
  证的是 Lean 模型里的定义展开，不是运行时登记表的实现。
  #print axioms 应为空（零公理）。
-/
set_option autoImplicit false

theorem F_NPL_04 (i j : SId) :
    sig i = sig j ∧ canon (spec i) ≠ canon (spec j) → coexist i j := by
  intro h hdup
  exact h.2 hdup.2

#print axioms F_NPL_04
