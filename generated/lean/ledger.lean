/-
  自动生成：py/lean_sketch.py（勿手改）｜书：ledger｜公式 7 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开；本册有 2 条公式定不了类型（首个：PGL-03：PGL-03: 类型对不上 id vs claim （count 的实参）），整册退旧译法；本册降级 3 处（因：语义档定不了类型，回落到旧骨架的桩／过桥／元组降级）。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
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

  本册改写/降级 3 处（逐条注释在公理上方）：
    · PGL-03：数字字面量经 `uNum` 进论域（U 里没有原生数）
    · PGL-13：数字字面量经 `uNum` 进论域（U 里没有原生数）
    · PGL-13：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom uNum : Nat → U
axiom uGt : U → U → Prop

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom Pg : U
axiom adjudged : U → U → Prop
axiom ancestor : U → U → Prop
axiom batch : U → U
axiom body : U → U
axiom carries : U → Prop
axiom checkpoint_red : U → Prop
axiom ckhead : U → Prop
axiom ckpt : U → Prop
axiom control_page : U → Prop
axiom count : U → U
axiom dh : U → U
axiom fields : U → U
axiom genesis : U → Prop
axiom ledger.control : U
axiom manifest : U → U → Prop
axiom mset : U → U
axiom nodup : U → Prop
axiom openf : U → U
axiom parents : U → U
axiom pid : U → U
axiom rep : U → U
axiom sid : U → U
axiom union : U → U → U
axiom unresolved : U → U → Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [PGL-01] 内容寻址
--   原文：∀ p . p ∈ Pg → (pid(p) = rep(p) ∧ (∀ q . q ∈ Pg ∧ pid(q) = pid(p) → body(q) = body(p)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_PGL_01 : (∀ p : U, ((Mem p Pg) → (And (Eq (pid p) (rep p)) (∀ q : U, ((And (Mem q Pg) (Eq (pid q) (pid p))) → (Eq (body q) (body p)))))))

-- [PGL-03] 因果闭合
--   原文：∀ p . p ∈ Pg → ((count(parents(p)) = 0 ⟺ genesis(p)) ∧ parents(p) ⊆ Pg ∧ ¬ancestor(p, p))
--   注：数字字面量经 `uNum` 进论域（U 里没有原生数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_PGL_03 : (∀ p : U, ((Mem p Pg) → (And (And (Iff (Eq (count (parents p)) (uNum 0)) (genesis p)) (Subset (parents p) Pg)) (Not (ancestor p p)))))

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

-- [PGL-13] 批清单完整
--   原文：∀ bt . (count(batch(bt)) > 0 ∧ bt ≠ ledger.control → (∃ m . manifest(m, bt) ∧ mset(m) = batch(bt) ∧ (∀ m2 . manifest(m2, bt) → m2 = m) ∧ (∀ p . p ∈ batch(bt) → ancestor(p, m))))
--   注：数字字面量经 `uNum` 进论域（U 里没有原生数）
--   注：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_PGL_13 : (∀ bt : U, ((And (uGt (count (batch bt)) (uNum 0)) (Ne bt ledger.control)) → (∃ m : U, (And (And (And (manifest m bt) (Eq (mset m) (batch bt))) (∀ m2 : U, ((manifest m2 bt) → (Eq m2 m)))) (∀ p : U, ((Mem p (batch bt)) → (ancestor p m)))))))

-- [PGL-14] 检查点单调
--   原文：(checkpoint_red(Pg) ⟺ ((∃ c1 . ∃ c2 . ckhead(c1) ∧ ckhead(c2) ∧ c1 ≠ c2) ∨ (∃ p . p ∈ Pg ∧ ¬control_page(p) ∧ ¬(∃ c . ckpt(c) ∧ ckhead(c) ∧ ancestor(p, c)))))
axiom F_PGL_14 : (Iff (checkpoint_red Pg) (Or (∃ c1 : U, (∃ c2 : U, (And (And (ckhead c1) (ckhead c2)) (Ne c1 c2)))) (∃ p : U, (And (And (Mem p Pg) (Not (control_page p))) (Not (∃ c : U, (And (And (ckpt c) (ckhead c)) (ancestor p c))))))))
