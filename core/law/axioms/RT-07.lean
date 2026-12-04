/-
  RT-07 炼过（公式级定理，C-roundtrip 批 2026-12-04）。

  公式（core/mathematical-model/roundtrip-closure.toml）：
    minted(m) ⟺ ∃ f . m ∈ src(f)
  定义出处：minted 的定义就是「被某条公式认作源料」这条存在关系
  （模型书 gloss「被某条公式认作源料，就是炼过」）；src 的落地见
  core/law/axioms/models/roundtrip.lean 的 def src。

  证明边界：本条是**定义式定理**（Iff.rfl）——把条文从公理改写成定义，
  不新增数学保证（承 T0 侦察 §2.3「RT-07 属定义式」）。证的是 Lean 模型
  里「炼过＝在某个公式溯源集里」，不是 runtime/ 的溯源表抽取。
  #print axioms 应为空（零公理）。
-/
set_option autoImplicit false

theorem F_RT_07 (m : SClaim) :
    minted m ↔ ∃ f : List SClaim, m ∈ src f := Iff.rfl

#print axioms F_RT_07
