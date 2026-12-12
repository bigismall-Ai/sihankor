/-
  自动生成：py/lean_sketch.py（勿手改）｜书：ledger｜公式 8 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SId : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom SId : Type

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom Pg : List SId
axiom adjudged : SId → SId → Prop
axiom ancestor : SId → SId → Prop
axiom batch : SId → List SId
axiom body : SId → SId
axiom by_door : SId → Prop
axiom carries : SId → Prop
axiom checkpoint_red : List SId → Prop
axiom ckhead : SId → Prop
axiom ckpt : SId → Prop
axiom control_page : SId → Prop
axiom count : List SId → Nat
axiom dh : SId → SId
axiom effective : SId → Prop
axiom fields : SId → List SId
axiom genesis : SId → Prop
axiom has_ticket : SId → Prop
axiom inh_rejected : SId → Prop
axiom ledger.control : SId
axiom manifest : SId → SId → Prop
axiom mset : SId → List SId
axiom nodup : List SId → Prop
axiom openf : SId → List SId
axiom parents : SId → List SId
axiom pid : SId → SId
axiom rep : SId → SId
axiom sid : SId → SId
axiom spawned : SId → Prop
axiom union : List SId → List SId → List SId
axiom unresolved : SId → SId → Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [PGL-01] 内容寻址
--   原文：∀ p . p ∈ Pg → (pid(p) = rep(p) ∧ (∀ q . q ∈ Pg ∧ pid(q) = pid(p) → body(q) = body(p)))
axiom F_PGL_01 : (∀ p : SId, ((p ∈ Pg) → (And (Eq (pid p) (rep p)) (∀ q : SId, ((And (q ∈ Pg) (Eq (pid q) (pid p))) → (Eq (body q) (body p)))))))

-- [PGL-03] 因果闭合
--   原文：∀ p . p ∈ Pg → ((count(parents(p)) = 0 ⟺ genesis(p)) ∧ parents(p) ⊆ Pg ∧ ¬ancestor(p, p))
axiom F_PGL_03 : (∀ p : SId, ((p ∈ Pg) → (And (And (Iff (Eq (count (parents p)) 0) (genesis p)) (∀ sub1 : SId, (sub1 ∈ (parents p) → sub1 ∈ Pg))) (Not (ancestor p p)))))

-- [PGL-04] 并集幂等
--   原文：∀ x . nodup(x) → (union(x, x) = x ∧ union(union(x, x), x) = union(x, union(x, x)))
axiom F_PGL_04 : (∀ x : List SId, ((nodup x) → (And (Eq (union x x) x) (Eq (union (union x x) x) (union x (union x x))))))

-- [PGL-06] 脱敏边界
--   原文：∀ p . p ∈ Pg → (fields(p) = openf(p) ∧ ¬carries(p))
axiom F_PGL_06 : (∀ p : SId, ((p ∈ Pg) → (And (Eq (fields p) (openf p)) (Not (carries p)))))

-- [PGL-09] 决定唯一
--   原文：∀ a . ∀ b . (unresolved(a, b) ⟺ (sid(a) = sid(b) ∧ dh(a) ≠ dh(b) ∧ ¬ancestor(a, b) ∧ ¬ancestor(b, a) ∧ ¬adjudged(a, b)))
axiom F_PGL_09 : (∀ a : SId, (∀ b : SId, (Iff (unresolved a b) (And (And (And (And (Eq (sid a) (sid b)) (Ne (dh a) (dh b))) (Not (ancestor a b))) (Not (ancestor b a))) (Not (adjudged a b))))))

-- [PGL-13] 批清单完整
--   原文：∀ bt . (count(batch(bt)) > 0 ∧ bt ≠ ledger.control → (∃ m . manifest(m, bt) ∧ mset(m) = batch(bt) ∧ (∀ m2 . manifest(m2, bt) → m2 = m) ∧ (∀ p . p ∈ batch(bt) → ancestor(p, m))))
axiom F_PGL_13 : (∀ bt : SId, ((And ((count (batch bt)) > 0) (Ne bt ledger.control)) → (∃ m : SId, (And (And (And (manifest m bt) (Eq (mset m) (batch bt))) (∀ m2 : SId, ((manifest m2 bt) → (Eq m2 m)))) (∀ p : SId, ((p ∈ (batch bt)) → (ancestor p m)))))))

-- [PGL-14] 检查点单调
--   原文：(checkpoint_red(Pg) ⟺ ((∃ c1 . ∃ c2 . ckhead(c1) ∧ ckhead(c2) ∧ c1 ≠ c2) ∨ (∃ p . p ∈ Pg ∧ ¬control_page(p) ∧ ¬(∃ c . ckpt(c) ∧ ckhead(c) ∧ ancestor(p, c)))))
axiom F_PGL_14 : (Iff (checkpoint_red Pg) (Or (∃ c1 : SId, (∃ c2 : SId, (And (And (ckhead c1) (ckhead c2)) (Ne c1 c2)))) (∃ p : SId, (And (And (p ∈ Pg) (Not (control_page p))) (Not (∃ c : SId, (And (And (ckpt c) (ckhead c)) (ancestor p c))))))))

-- [PGL-15] 覆盖凭票
--   原文：(∀ o . o ∈ Ov → (effective(o) ⟺ (by_door(o) ∧ has_ticket(o)))) ∧ (∀ f . f ∈ Inh → (inh_rejected(f) ∧ ¬spawned(f)))
axiom F_PGL_15 (Ov Inh : List SId) : (And (∀ o : SId, ((o ∈ Ov) → (Iff (effective o) (And (by_door o) (has_ticket o))))) (∀ f : SId, ((f ∈ Inh) → (And (inh_rejected f) (Not (spawned f))))))
