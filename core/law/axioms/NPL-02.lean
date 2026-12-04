/-
  NPL-02 机械判重（公式级定理，B1 批 2026-12-04）。

  公式（core/mathematical-model/nameplate-registry.toml）：
    dup(i, j) ⟺ sig(i) = sig(j) ∧ canon(spec(i)) = canon(spec(j))

  定义出处：dup 的定义就是这条公式本身（定义式定理，承侦察 §2.3 的诚实口径——
  把条文从公理改写成定义，不新增保证）。canon／sig／spec 的落地见
  core/law/axioms/models/nameplate.lean 各 def 头部。

  证明边界：证的是「按本模型的 def 展开，两边同义」，不是运行时登记表的实现。
  证明为定义展开（Iff.rfl）；#print axioms 应为空（零公理）。
-/
set_option autoImplicit false

theorem F_NPL_02 (i j : SId) :
    dup i j ↔ sig i = sig j ∧ canon (spec i) = canon (spec j) := Iff.rfl

#print axioms F_NPL_02
