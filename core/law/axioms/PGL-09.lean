/-
  PGL-09 决定唯一（公式级定理，C-ledger 批 2026-12-04）。

  公式（core/mathematical-model/ledger.toml）：
    ∀ a . ∀ b . (unresolved(a, b) ⟺ (sid(a) = sid(b) ∧ dh(a) ≠ dh(b) ∧
      ¬ancestor(a, b) ∧ ¬ancestor(b, a) ∧ ¬adjudged(a, b)))

  定义出处：unresolved 的定义就是这条公式本身（定义式定理，承 T0 侦察
  §2.3 的诚实口径——把条文从公理改写成定义，不新增保证）。sid／dh 见
  models/ledger.lean 各 def 头部；ancestor／adjudged 在定义层是不透明关系
  （页图与裁决页是运行时账体数据，本批未建模型，见定义层头注）。

  证明边界：证的是「按本模型 def 展开，两边同义」；括号按公式 AST 的左结合
  次序写，故为 Iff.rfl。运行时 py/page_ledger/conflict.py:293 unresolved 的
  行为（裁决页覆盖双方且为双方后代）由 adjudged 这一不透明符号承接，本定理
  不证其内部语义。#print axioms 应为空。
-/
set_option autoImplicit false

theorem F_PGL_09 (a b : SId) :
    unresolved a b ↔
      ((((sid a = sid b ∧ dh a ≠ dh b) ∧ ¬ ancestor a b) ∧ ¬ ancestor b a)
        ∧ ¬ adjudged a b) := Iff.rfl

#print axioms F_PGL_09
