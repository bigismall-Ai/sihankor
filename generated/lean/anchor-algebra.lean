/-
  自动生成：py/lean_sketch.py（勿手改）｜书：anchor-algebra｜公式 9 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  骨架零件（只保类型，不表达语义）：
    U : Type                     —— 统一论域（参数与返回值同型）
    Mem Subset : U → U → Prop    —— ∈ / ⊆ 的关系桩（不建集合论）
    uNum : Nat → U               —— 数字字面量进论域
    Pair : U → U → U             —— 元组降级（右嵌套，只保结构）
    boolOf : Prop → U            —— 谓词落到项位的过桥
    uBool : U → Prop             —— 项落到布尔位的过桥
    uAdd uSub uMul uDiv uPow      —— 算式算子桩（只保元数）
    uUnion uInter uLe uGe uLt uGt —— 集合/序算子桩（只保元数）

  译法：call→套用；id→变量；num→uNum；∧∨¬⟺＝≠→And/Or/Not/Iff/Eq/Ne；
        →→Lean 箭头（Lean 4 无 Implies）；∈→Mem；⊆→Subset；∀∃→∀/∃ x : U。
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom anchor.accept : U
axiom anchor.candidate : U → Prop
axiom anchor.edge.all : U → U
axiom anchor.ekind : U → U
axiom anchor.ekind.check : U
axiom anchor.ekind.proof : U
axiom anchor.ekind.stat : U
axiom anchor.ekind.trace : U
axiom anchor.eps : U → Prop
axiom anchor.eps.draft : U → Prop
axiom anchor.eps.ok : U → Prop
axiom anchor.eps.refs : U → U
axiom anchor.exec.touch : U → Prop
axiom anchor.expired : U → Prop
axiom anchor.expiry.on : U → Prop
axiom anchor.fits : U → Prop
axiom anchor.link : U → U → U → Prop
axiom anchor.pass : U → Prop
axiom anchor.phi : U → Prop
axiom anchor.phi.ok : U → Prop
axiom anchor.post.holds : U → Prop
axiom anchor.post.on : U → Prop
axiom anchor.pre.holds : U → Prop
axiom anchor.pre.on : U → Prop
axiom anchor.quarantine : U
axiom anchor.registered : U → Prop
axiom anchor.reject : U
axiom anchor.review.on : U → Prop
axiom anchor.sem : U → Prop
axiom anchor.tau : U → Prop
axiom anchor.theta : U → Prop
axiom anchor.untrusted : U → Prop
axiom anchor.verdict : U → U

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [ANC-01] 锚点五元齐
--   原文：anchor.registered(z) ⟺ anchor.tau(z) ∧ anchor.sem(z) ∧ anchor.phi(z) ∧ anchor.eps(z) ∧ anchor.theta(z)
axiom F_ANC_01 (z : U) : (Iff (anchor.registered z) (And (And (And (And (anchor.tau z) (anchor.sem z)) (anchor.phi z)) (anchor.eps z)) (anchor.theta z)))

-- [ANC-02] 边携带契约
--   原文：anchor.link(e, x, y) → anchor.pre.on(e) ∧ anchor.post.on(e)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ANC_02 (e x y : U) : ((anchor.link e x y) → (And (anchor.pre.on e) (anchor.post.on e)))

-- [ANC-03] 逐边五查
--   原文：anchor.pass(e) ⟺ anchor.fits(e) ∧ anchor.pre.holds(e) ∧ anchor.post.holds(e) ∧ anchor.phi.ok(e) ∧ anchor.eps.ok(e)
axiom F_ANC_03 (e : U) : (Iff (anchor.pass e) (And (And (And (And (anchor.fits e) (anchor.pre.holds e)) (anchor.post.holds e)) (anchor.phi.ok e)) (anchor.eps.ok e)))

-- [ANC-04] 判定三值闭集
--   原文：anchor.verdict(anc) = anchor.accept ∨ anchor.verdict(anc) = anchor.reject ∨ anchor.verdict(anc) = anchor.quarantine
axiom F_ANC_04 (anc : U) : (Or (Or (Eq (anchor.verdict anc) anchor.accept) (Eq (anchor.verdict anc) anchor.reject)) (Eq (anchor.verdict anc) anchor.quarantine))

-- [ANC-05] 隔离带复核与期限
--   原文：anchor.verdict(anc) = anchor.quarantine → anchor.review.on(anc) ∧ anchor.expiry.on(anc) ∧ (anchor.expired(anc) → anchor.verdict(anc) = anchor.reject)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ANC_05 (anc : U) : ((Eq (anchor.verdict anc) anchor.quarantine) → (And (And (anchor.review.on anc) (anchor.expiry.on anc)) ((anchor.expired anc) → (Eq (anchor.verdict anc) anchor.reject))))

-- [ANC-06] 一边拒整链退
--   原文：(∃ e . e ∈ anchor.edge.all(anc) ∧ ¬anchor.pass(e)) → anchor.verdict(anc) = anchor.reject
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ANC_06 (anc : U) : ((∃ e : U, (And (Mem e (anchor.edge.all anc)) (Not (anchor.pass e)))) → (Eq (anchor.verdict anc) anchor.reject))

-- [ANC-08] 证据分型闭集
--   原文：anchor.ekind(e) = anchor.ekind.proof ∨ anchor.ekind(e) = anchor.ekind.check ∨ anchor.ekind(e) = anchor.ekind.trace ∨ anchor.ekind(e) = anchor.ekind.stat
axiom F_ANC_08 (e : U) : (Or (Or (Or (Eq (anchor.ekind e) anchor.ekind.proof) (Eq (anchor.ekind e) anchor.ekind.check)) (Eq (anchor.ekind e) anchor.ekind.trace)) (Eq (anchor.ekind e) anchor.ekind.stat))

-- [ANC-09] 证据件必带种类
--   原文：anchor.eps(z) → (∀ e . (e ∈ anchor.eps.refs(z) → (anchor.ekind(e) = anchor.ekind.proof ∨ anchor.ekind(e) = anchor.ekind.check ∨ anchor.ekind(e) = anchor.ekind.trace ∨ anchor.ekind(e) = anchor.ekind.stat)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ANC_09 (z : U) : ((anchor.eps z) → (∀ e : U, ((Mem e (anchor.eps.refs z)) → (Or (Or (Or (Eq (anchor.ekind e) anchor.ekind.proof) (Eq (anchor.ekind e) anchor.ekind.check)) (Eq (anchor.ekind e) anchor.ekind.trace)) (Eq (anchor.ekind e) anchor.ekind.stat)))))

-- [ANC-10] 不可信通道收口
--   原文：anchor.untrusted(c) → (anchor.candidate(c) ∧ anchor.eps.draft(c) ∧ ¬anchor.exec.touch(c))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ANC_10 (c : U) : ((anchor.untrusted c) → (And (And (anchor.candidate c) (anchor.eps.draft c)) (Not (anchor.exec.touch c))))
