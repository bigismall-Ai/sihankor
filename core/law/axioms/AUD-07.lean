/-
  AUD-07 跑两遍一个样（公式级定理，U1 图／审计／锚批 2026-12-04）。

  公式（core/mathematical-model/tide-transaction.toml）：
    idempotent(x) ⟺ after(x, x) = x
  定义出处：core/law/axioms/models/tide.lean 的 def idempotent（按本条条文把
  「幂等」定义为「连跑两遍与跑一遍相等」）；after 是签名里的二元运算，本模型取
  加法（非恒常函数），具体算法不属于本条内容。

  证明边界：本条是**定义式定理**（Iff.rfl）——把条文从公理改写成定义，不新增
  数学保证（承 T0 侦察 §2.3「定义式」口径）。证的是 Lean 模型里「幂等＝连跑两遍
  一个样」，不是 runtime/ audit 实现的 refinement。
  #print axioms 应为空（零公理）。
-/
set_option autoImplicit false

theorem F_AUD_07 (x : SId) :
    (idempotent x ↔ after x x = x) := Iff.rfl

#print axioms F_AUD_07
