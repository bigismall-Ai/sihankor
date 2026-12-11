/-
  自动生成：py/lean_sketch.py（勿手改）｜书：ledger｜公式 8 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）；本册整册仍 fallback（1 条公式定不了类型）。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  混排：2 条公式出真类型（其中 0 条经 id→content coercion），其符号住 `Coerced` 命名空间；其余公式仍走旧译法（U 侧同名符号不混排）。
  本册 coercion 0 次（没有引用被取值的公式）。
  本册降级 0 处（只计仍走旧译法的公式，逐条注释在公理上方）：

  骨架零件（旧译法侧，只保类型，不表达语义）：
    U : Type｜Mem Subset : U → U → Prop｜uNum Pair boolOf uBool｜uAdd…uGt
-/

set_option autoImplicit false

-- ── 骨架零件（旧译法侧）────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop

-- ── 旧译法符号表（U 侧）───────────────────────────────────
axiom Pg : U
axiom adjudged : U → U → Prop
axiom ancestor : U → U → Prop
axiom body : U → U
axiom by_door : U → Prop
axiom carries : U → Prop
axiom checkpoint_red : U → Prop
axiom ckhead : U → Prop
axiom ckpt : U → Prop
axiom control_page : U → Prop
axiom dh : U → U
axiom effective : U → Prop
axiom fields : U → U
axiom has_ticket : U → Prop
axiom inh_rejected : U → Prop
axiom nodup : U → Prop
axiom openf : U → U
axiom pid : U → U
axiom rep : U → U
axiom sid : U → U
axiom spawned : U → Prop
axiom union : U → U → U
axiom unresolved : U → U → Prop

-- ── 真类型零件（core/law/sorts.toml）──────────────────────
axiom SId : Type

-- ── 真类型符号（Coerced 命名空间，与 U 侧隔离）─────────────
namespace Coerced
axiom Pg : List SId
axiom ancestor : SId → SId → Prop
axiom batch : SId → List SId
axiom count : List SId → Nat
axiom genesis : SId → Prop
axiom ledger.control : SId
axiom manifest : SId → SId → Prop
axiom mset : SId → List SId
axiom parents : SId → List SId
end Coerced

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [PGL-01] 内容寻址
--   原文：∀ p . p ∈ Pg → (pid(p) = rep(p) ∧ (∀ q . q ∈ Pg ∧ pid(q) = pid(p) → body(q) = body(p)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_PGL_01 : (∀ p : U, ((Mem p Pg) → (And (Eq (pid p) (rep p)) (∀ q : U, ((And (Mem q Pg) (Eq (pid q) (pid p))) → (Eq (body q) (body p)))))))

-- [PGL-03] 因果闭合（真类型）
--   原文：∀ p . p ∈ Pg → ((count(parents(p)) = 0 ⟺ genesis(p)) ∧ parents(p) ⊆ Pg ∧ ¬ancestor(p, p))
axiom F_PGL_03 : (∀ p : SId, ((p ∈ Coerced.Pg) → (And (And (Iff (Eq (Coerced.count (Coerced.parents p)) 0) (Coerced.genesis p)) (∀ sub2 : SId, (sub2 ∈ (Coerced.parents p) → sub2 ∈ Coerced.Pg))) (Not (Coerced.ancestor p p)))))

-- [PGL-04] 并集幂等
--   原文：∀ x . nodup(x) → (union(x, x) = x ∧ union(union(x, x), x) = union(x, union(x, x)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_PGL_04 : (∀ x : U, ((nodup x) → (And (Eq (union x x) x) (Eq (union (union x x) x) (union x (union x x))))))

-- [PGL-06] 脱敏边界
--   原文：∀ p . p ∈ Pg → (fields(p) = openf(p) ∧ ¬carries(p))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_PGL_06 : (∀ p : U, ((Mem p Pg) → (And (Eq (fields p) (openf p)) (Not (carries p)))))

-- [PGL-09] 决定唯一
--   原文：∀ a . ∀ b . (unresolved(a, b) ⟺ (sid(a) = sid(b) ∧ dh(a) ≠ dh(b) ∧ ¬ancestor(a, b) ∧ ¬ancestor(b, a) ∧ ¬adjudged(a, b)))
axiom F_PGL_09 : (∀ a : U, (∀ b : U, (Iff (unresolved a b) (And (And (And (And (Eq (sid a) (sid b)) (Ne (dh a) (dh b))) (Not (ancestor a b))) (Not (ancestor b a))) (Not (adjudged a b))))))

-- [PGL-13] 批清单完整（真类型）
--   原文：∀ bt . (count(batch(bt)) > 0 ∧ bt ≠ ledger.control → (∃ m . manifest(m, bt) ∧ mset(m) = batch(bt) ∧ (∀ m2 . manifest(m2, bt) → m2 = m) ∧ (∀ p . p ∈ batch(bt) → ancestor(p, m))))
axiom F_PGL_13 : (∀ bt : SId, ((And ((Coerced.count (Coerced.batch bt)) > 0) (Ne bt Coerced.ledger.control)) → (∃ m : SId, (And (And (And (Coerced.manifest m bt) (Eq (Coerced.mset m) (Coerced.batch bt))) (∀ m2 : SId, ((Coerced.manifest m2 bt) → (Eq m2 m)))) (∀ p : SId, ((p ∈ (Coerced.batch bt)) → (Coerced.ancestor p m)))))))

-- [PGL-14] 检查点单调
--   原文：(checkpoint_red(Pg) ⟺ ((∃ c1 . ∃ c2 . ckhead(c1) ∧ ckhead(c2) ∧ c1 ≠ c2) ∨ (∃ p . p ∈ Pg ∧ ¬control_page(p) ∧ ¬(∃ c . ckpt(c) ∧ ckhead(c) ∧ ancestor(p, c)))))
axiom F_PGL_14 : (Iff (checkpoint_red Pg) (Or (∃ c1 : U, (∃ c2 : U, (And (And (ckhead c1) (ckhead c2)) (Ne c1 c2)))) (∃ p : U, (And (And (Mem p Pg) (Not (control_page p))) (Not (∃ c : U, (And (And (ckpt c) (ckhead c)) (ancestor p c))))))))

-- [PGL-15] 覆盖凭票
--   原文：(∀ o . o ∈ Ov → (effective(o) ⟺ (by_door(o) ∧ has_ticket(o)))) ∧ (∀ f . f ∈ Inh → (inh_rejected(f) ∧ ¬spawned(f)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_PGL_15 (Ov Inh : U) : (And (∀ o : U, ((Mem o Ov) → (Iff (effective o) (And (by_door o) (has_ticket o))))) (∀ f : U, ((Mem f Inh) → (And (inh_rejected f) (Not (spawned f))))))
