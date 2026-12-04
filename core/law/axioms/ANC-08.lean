/-
  ANC-08 证据分型闭集（公式级定理，U1 图／审计／锚批 2026-12-04）。

  公式（core/mathematical-model/anchor-algebra.toml）：
    anchor.ekind(e) = anchor.ekind.proof ∨ anchor.ekind(e) = anchor.ekind.check
      ∨ anchor.ekind(e) = anchor.ekind.trace ∨ anchor.ekind(e) = anchor.ekind.stat
  定义出处：core/law/axioms/models/anchor.lean——SEvidence 带四值种类标签
  （EKind：proof／check／trace／stat）；anchor.ekind 按标签投影成互不相同的编号
  （0／1／2／3，非恒常函数）；四个零元常量是这四个编号。

  证明边界：本条是**枚举闭集**的穷举证明（cases 四构造子），不是把 ekind 定义成
  常函数来凑。证的是「证据种类只有四值」；不建证据引用表 anchor.eps.refs
  （ANC-09 因此仍登记 assumed）。零 axiom 引入四值性、零 sorry。
  #print axioms 应为空（零公理）。
-/
set_option autoImplicit false

theorem F_ANC_08 (e : SEvidence) :
    (((anchor.ekind e = anchor.ekind.proof ∨ anchor.ekind e = anchor.ekind.check)
        ∨ anchor.ekind e = anchor.ekind.trace) ∨ anchor.ekind e = anchor.ekind.stat) := by
  obtain ⟨k, _n⟩ := e
  cases k
  · exact Or.inl (Or.inl (Or.inl rfl))
  · exact Or.inl (Or.inl (Or.inr rfl))
  · exact Or.inl (Or.inr rfl)
  · exact Or.inr rfl

#print axioms F_ANC_08
