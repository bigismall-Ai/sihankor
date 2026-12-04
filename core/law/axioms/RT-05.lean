/-
  RT-05 新鲜（公式级定理，C-roundtrip 批 2026-12-04）。

  公式（core/mathematical-model/roundtrip-closure.toml）：
    stale.test(form) ⟺ prov(form) ≠ cur(material)
  定义出处：stale.test 的定义就是「钉版 ≠ 现行」这条关系（模型书 gloss
  「材料改了版，公式这边是算出来的陈旧」）；prov／cur 的落地见
  core/law/axioms/models/roundtrip.lean 各 def 头部。

  证明边界（诚实口径）：
   · 本条是**定义式定理**（Iff.rfl）：把条文从公理改写成定义，不新增数学保证；
     承 T0 侦察 §2.3「RT-05 属定义式」。
   · 公式把 material 渲染成自由变量（∀ material），而 stale.test 的元数是一元；
     本模型把 cur 取作全书固定「在架版本」（对 material 擦除），故两边定义等价。
     若不擦除（cur 随材料变），该全称式是假的——反例：prov=现行版本甲、
     material=版本乙时，stale 为假而 prov≠cur 为真。这一作用域收窄写在模型头注
     与本批 REPORT，不冒充「对任意材料都成立」。
   · 证的是 Lean 模型，不是 runtime/ 的陈旧检测实现。
  #print axioms 应为空（零公理）。
-/
set_option autoImplicit false

theorem F_RT_05 (form : List SClaim) (material : SContent) :
    stale.test form ↔ prov form ≠ cur material := Iff.rfl

#print axioms F_RT_05
