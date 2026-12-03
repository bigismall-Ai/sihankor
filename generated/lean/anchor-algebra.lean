/-
  自动生成：py/lean_sketch.py（勿手改）｜书：anchor-algebra｜公式 9 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SEvidence SId SVerdict : Type  —— sorts.toml 里 params=0 的不透明种类
    （∈／⊆／Σ／∪ 不立公理桩：一律译成 Lean 核心的真运算——
      ∈ 用 List.Mem，⊆ 展开成 ∀-包含，Σ 用 List.foldr，∪ 用 List.append；
      ∩ 要可判等、核心不透明种类没有该实例，本轨不接，遇即整册退旧译法。）

  译法：call→套用；id→变量；num→Nat 字面量；∧∨¬⟺＝≠→And/Or/Not/Iff/Eq/Ne；
        →→Lean 箭头；∈→List.Mem；⊆→∀-包含；≤≥+-*/^→真运算；元组→Prod.mk；
        Σ→List.foldr；∪→List.append；有界量词→∀/∃＋成员前提；
        ∀∃→∀/∃ x : 真类型。
-/

set_option autoImplicit false

-- ── 类型层零件（core/law/sorts.toml）─────────────────────────
axiom SEvidence : Type
axiom SId : Type
axiom SVerdict : Type

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom anchor.accept : SVerdict
axiom anchor.candidate : SId → Prop
axiom anchor.edge.all : SId → List SId
axiom anchor.ekind : SEvidence → SId
axiom anchor.ekind.check : SId
axiom anchor.ekind.proof : SId
axiom anchor.ekind.stat : SId
axiom anchor.ekind.trace : SId
axiom anchor.eps : SId → Prop
axiom anchor.eps.draft : SId → Prop
axiom anchor.eps.ok : SId → Prop
axiom anchor.eps.refs : SId → List SEvidence
axiom anchor.exec.touch : SId → Prop
axiom anchor.expired : SId → Prop
axiom anchor.expiry.on : SId → Prop
axiom anchor.fits : SId → Prop
axiom anchor.link : SId → SId → SId → Prop
axiom anchor.pass : SId → Prop
axiom anchor.phi : SId → Prop
axiom anchor.phi.ok : SId → Prop
axiom anchor.post.holds : SId → Prop
axiom anchor.post.on : SId → Prop
axiom anchor.pre.holds : SId → Prop
axiom anchor.pre.on : SId → Prop
axiom anchor.quarantine : SVerdict
axiom anchor.registered : SId → Prop
axiom anchor.reject : SVerdict
axiom anchor.review.on : SId → Prop
axiom anchor.sem : SId → Prop
axiom anchor.tau : SId → Prop
axiom anchor.theta : SId → Prop
axiom anchor.untrusted : SId → Prop
axiom anchor.verdict : SId → SVerdict

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [ANC-01] 锚点五元齐
--   原文：anchor.registered(z) ⟺ anchor.tau(z) ∧ anchor.sem(z) ∧ anchor.phi(z) ∧ anchor.eps(z) ∧ anchor.theta(z)
axiom F_ANC_01 (z : SId) : (Iff (anchor.registered z) (And (And (And (And (anchor.tau z) (anchor.sem z)) (anchor.phi z)) (anchor.eps z)) (anchor.theta z)))

-- [ANC-02] 边携带契约
--   原文：anchor.link(e, x, y) → anchor.pre.on(e) ∧ anchor.post.on(e)
axiom F_ANC_02 (e x y : SId) : ((anchor.link e x y) → (And (anchor.pre.on e) (anchor.post.on e)))

-- [ANC-03] 逐边五查
--   原文：anchor.pass(e) ⟺ anchor.fits(e) ∧ anchor.pre.holds(e) ∧ anchor.post.holds(e) ∧ anchor.phi.ok(e) ∧ anchor.eps.ok(e)
axiom F_ANC_03 (e : SId) : (Iff (anchor.pass e) (And (And (And (And (anchor.fits e) (anchor.pre.holds e)) (anchor.post.holds e)) (anchor.phi.ok e)) (anchor.eps.ok e)))

-- [ANC-04] 判定三值闭集
--   原文：anchor.verdict(anc) = anchor.accept ∨ anchor.verdict(anc) = anchor.reject ∨ anchor.verdict(anc) = anchor.quarantine
axiom F_ANC_04 (anc : SId) : (Or (Or (Eq (anchor.verdict anc) anchor.accept) (Eq (anchor.verdict anc) anchor.reject)) (Eq (anchor.verdict anc) anchor.quarantine))

-- [ANC-05] 隔离带复核与期限
--   原文：anchor.verdict(anc) = anchor.quarantine → anchor.review.on(anc) ∧ anchor.expiry.on(anc) ∧ (anchor.expired(anc) → anchor.verdict(anc) = anchor.reject)
axiom F_ANC_05 (anc : SId) : ((Eq (anchor.verdict anc) anchor.quarantine) → (And (And (anchor.review.on anc) (anchor.expiry.on anc)) ((anchor.expired anc) → (Eq (anchor.verdict anc) anchor.reject))))

-- [ANC-06] 一边拒整链退
--   原文：(∃ e . e ∈ anchor.edge.all(anc) ∧ ¬anchor.pass(e)) → anchor.verdict(anc) = anchor.reject
axiom F_ANC_06 (anc : SId) : ((∃ e : SId, (And (e ∈ (anchor.edge.all anc)) (Not (anchor.pass e)))) → (Eq (anchor.verdict anc) anchor.reject))

-- [ANC-08] 证据分型闭集
--   原文：anchor.ekind(e) = anchor.ekind.proof ∨ anchor.ekind(e) = anchor.ekind.check ∨ anchor.ekind(e) = anchor.ekind.trace ∨ anchor.ekind(e) = anchor.ekind.stat
axiom F_ANC_08 (e : SEvidence) : (Or (Or (Or (Eq (anchor.ekind e) anchor.ekind.proof) (Eq (anchor.ekind e) anchor.ekind.check)) (Eq (anchor.ekind e) anchor.ekind.trace)) (Eq (anchor.ekind e) anchor.ekind.stat))

-- [ANC-09] 证据件必带种类
--   原文：anchor.eps(z) → (∀ e . (e ∈ anchor.eps.refs(z) → (anchor.ekind(e) = anchor.ekind.proof ∨ anchor.ekind(e) = anchor.ekind.check ∨ anchor.ekind(e) = anchor.ekind.trace ∨ anchor.ekind(e) = anchor.ekind.stat)))
axiom F_ANC_09 (z : SId) : ((anchor.eps z) → (∀ e : SEvidence, ((e ∈ (anchor.eps.refs z)) → (Or (Or (Or (Eq (anchor.ekind e) anchor.ekind.proof) (Eq (anchor.ekind e) anchor.ekind.check)) (Eq (anchor.ekind e) anchor.ekind.trace)) (Eq (anchor.ekind e) anchor.ekind.stat)))))

-- [ANC-10] 不可信通道收口
--   原文：anchor.untrusted(c) → (anchor.candidate(c) ∧ anchor.eps.draft(c) ∧ ¬anchor.exec.touch(c))
axiom F_ANC_10 (c : SId) : ((anchor.untrusted c) → (And (And (anchor.candidate c) (anchor.eps.draft c)) (Not (anchor.exec.touch c))))
