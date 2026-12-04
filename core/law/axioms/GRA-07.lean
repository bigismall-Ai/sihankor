/-
  GRA-07 无环（公式级定理，U1 图／审计／锚批 2026-12-04）。

  公式（core/mathematical-model/tide-transaction.toml）：
    acyclic(G) ⟺ ¬cycle(G)
  定义出处：core/law/axioms/models/tide.lean 的 def acyclic（按本条条文把
  「无环」定义为「无环」——即不存在非空闭路）；cycle 在同文件由 edge／Reach
  独立定义（GRA-06 gloss 读法），不是常函数、不是 False 占位。

  证明边界：本条是**定义式定理**（Iff.rfl）——把条文从公理改写成定义，不新增
  数学保证（承 T0 侦察 §2.3「定义式」口径）。证的是 Lean 模型里「无环＝不成环」，
  不是 runtime/ 的图生成器抽取。
  #print axioms 应为空（零公理）。
-/
set_option autoImplicit false

theorem F_GRA_07 :
    (acyclic G ↔ ¬ cycle G) := Iff.rfl

#print axioms F_GRA_07
