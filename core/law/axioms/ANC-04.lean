/-
  ANC-04 判定三值闭集（公式级定理，U1 图／审计／锚批 2026-12-04）。

  公式（core/mathematical-model/anchor-algebra.toml）：
    anchor.verdict(anc) = anchor.accept ∨ anchor.verdict(anc) = anchor.reject
      ∨ anchor.verdict(anc) = anchor.quarantine
  定义出处：core/law/axioms/models/anchor.lean——SVerdict 取三构造子归纳类型
  （收下／退回／隔离，即本条条文的三值）；anchor.accept／reject／quarantine 是
  三个构造子；anchor.verdict 是任意 SId → SVerdict 的判定函数（本模型取 % 3，
  非恒常函数）。

  证明边界：本条是**枚举闭集**的穷举证明（cases 三构造子），不是定义平铺。
  证的是「判定的取值面只有三值」；不建 D(L) 内部五查（φ／ε），不证任何具体判定
  结果对。零 axiom 引入三值性、零 sorry。
  #print axioms 应为空（零公理）。
-/
set_option autoImplicit false

theorem F_ANC_04 (anc : SId) :
    ((anchor.verdict anc = anchor.accept ∨ anchor.verdict anc = anchor.reject)
      ∨ anchor.verdict anc = anchor.quarantine) := by
  cases anchor.verdict anc
  · exact Or.inl (Or.inl rfl)
  · exact Or.inl (Or.inr rfl)
  · exact Or.inr rfl

#print axioms F_ANC_04
