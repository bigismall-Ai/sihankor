/-
  CTX-07 交接不扩权（公式级定理，U2 context 批 2026-12-04）。

  公式（core/mathematical-model/context.toml）：
    handoff(a, b, t) → ctx(b, t) ⊆ (ctx(a, t) ∪ shared(a, b))

  定义出处：core/law/axioms/models/context.lean——Handoff 是「父上下文按掩码裁留
  ++ 明借清单 → 子上下文」的构造记录（built 是构造方程，不是包含关系）；ctx／shared／
  handoff 由同一个 theHandoff 投影（模型书 CTX-07；符号表 handoff : id -> id -> count、
  ctx : id -> count -> set content、shared : id -> id -> set content）。

  证明：交接发生 ⟹ 子上下文恰是父上下文的掩码子列加明借清单；掩码子列 ⊆ 父列，
  故整体 ⊆ 父列 ∪ 明借列。包含关系是构造的后果，不是前提。模型只建一轮一次交接
  （父子 a≠b 为「交接」一词的模型边界）。#print axioms 应为空。
-/
set_option autoImplicit false

theorem F_CTX_07 (a b : SId) (t : Nat) :
    handoff a b t → ∀ sub1 : SContent, sub1 ∈ ctx b t → sub1 ∈ ctx a t ++ shared a b := by
  intro h sub1 hs
  rcases h with ⟨ha, hb, ht⟩
  subst ha
  subst hb
  subst ht
  simp only [ctx, shared, theHandoff.ne, ite_true, ite_false, and_self] at hs ⊢
  rw [theHandoff.built] at hs
  rcases List.mem_append.mp hs with hin | hsh
  · exact List.mem_append_left _ (mem_maskFilter theHandoff.mask theHandoff.pctx sub1 hin)
  · exact List.mem_append_right _ hsh

#print axioms F_CTX_07
