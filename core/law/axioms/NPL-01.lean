/-
  NPL-01 铭牌三格（公式级定理，B1 批 2026-12-04）。

  公式（core/mathematical-model/nameplate-registry.toml）：
    plate_of(i) = (sig(i), spec(i), prov(i))

  定义出处：plate_of 的定义即三格投影（模型书 NPL-01「铭牌：口、规格、出处」）；
  sig／spec／prov 的落地与出处见 core/law/axioms/models/nameplate.lean 各 def 头部。

  证明边界：证「铭牌记录投影自己的三格」（Lean 元组右嵌套），不是运行时铭牌表抽取；
  证明为定义展开（rfl），#print axioms 应为空。
-/
set_option autoImplicit false

theorem F_NPL_01 (i : SId) :
    plate_of i = (sig i, spec i, prov i) := rfl

#print axioms F_NPL_01
