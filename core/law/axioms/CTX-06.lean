/-
  CTX-06 摘要保引用（公式级定理，U2 context 批 2026-12-04）。

  公式（core/mathematical-model/context.toml）：
    summary(x) → ctx.refs(x) ⊆ ctx.refs(original(x))

  定义出处：Content．digest 的引用集按 mask 从原文 refs 里挑（maskFilter），
  ctx.refs／original／summary 见 core/law/axioms/models/context.lean 各 def 头部
  （模型书 CTX-06；符号表 ctx.refs : content -> set content／summary : content／
  original : content -> content）。

  证明：不是定义式平铺——对内容分两支：原文不是摘要（前件假，空真）；摘要是
  掩码子列，用 mem_maskFilter 把子列成员拉回原列。模型边界：摘要只做「按掩码
  挑已有引用」，故不可能新增引用；「摘要正文是否真的来自原文」不在本条公式面内。
  #print axioms 应为空。
-/
set_option autoImplicit false

theorem F_CTX_06 (x : SContent) :
    summary x → ∀ sub1 : SContent, sub1 ∈ ctx.refs x → sub1 ∈ ctx.refs (original x) := by
  intro h sub1 hs
  cases x with
  | raw tag rs sl d => exact absurd h (by simp [summary])
  | digest tag src mask sl d =>
      show sub1 ∈ Content.refs src
      exact mem_maskFilter mask (Content.refs src) sub1 hs

#print axioms F_CTX_06
