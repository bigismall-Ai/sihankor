/-
  自动生成：py/lean_sketch.py（勿手改）｜书：lease｜公式 6 条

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

  本册改写/降级 2 处（逐条注释在公理上方）：
    · LSE-03：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · LSE-06：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom uLe : U → U → Prop
axiom uGe : U → U → Prop

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom ahead : U → U → U
axiom base : U → U
axiom branch : U → U
axiom close_ok : U → Prop
axiom count : U → U
axiom disposition : U → U
axiom expired : U → Prop
axiom holder : U → U
axiom is_commit : U → Prop
axiom lease.auto_clean : U
axiom lease.clean : U
axiom lease.human_decide : U
axiom lease.master : U
axiom lease.returned : U
axiom lease.sealed : U
axiom lease.stale : U
axiom ledgered : U → Prop
axiom merged : U → Prop
axiom renewed : U → Prop
axiom sealed_at : U → U
axiom state : U → U
axiom torn_down : U → Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [LSE-01] 同支互斥
--   原文：∀ l . ∀ m . (l ≠ m ∧ branch(l) = branch(m)) → (state(l) = lease.returned ∨ state(m) = lease.returned)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_01 : (∀ l : U, (∀ m : U, ((And (Ne l m) (Eq (branch l) (branch m))) → (Or (Eq (state l) lease.returned) (Eq (state m) lease.returned)))))

-- [LSE-02] 基线钉死
--   原文：state(l) = lease.sealed → ∃ c . ∃ h . ∃ t . base(l) = c ∧ is_commit(c) ∧ holder(l) = h ∧ sealed_at(l) = t
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_02 (l : U) : ((Eq (state l) lease.sealed) → (∃ c : U, (∃ h : U, (∃ t : U, (And (And (And (Eq (base l) c) (is_commit c)) (Eq (holder l) h)) (Eq (sealed_at l) t))))))

-- [LSE-03] 漂移即滞涨
--   原文：ahead(lease.master, base(l)) ≥ θ → state(l) = lease.stale
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_03 (l θ : U) : ((uGe (ahead lease.master (base l)) θ) → (Eq (state l) lease.stale))

-- [LSE-04] 到期三态
--   原文：(state(l) = lease.stale ∧ ¬renewed(l)) → (expired(l) ∧ (disposition(l) = lease.auto_clean ∨ disposition(l) = lease.human_decide ∨ disposition(l) = lease.clean))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_04 (l : U) : ((And (Eq (state l) lease.stale) (Not (renewed l))) → (And (expired l) (Or (Or (Eq (disposition l) lease.auto_clean) (Eq (disposition l) lease.human_decide)) (Eq (disposition l) lease.clean))))

-- [LSE-05] 归还完整
--   原文：state(l) = lease.returned ⟺ (close_ok(l) ∧ merged(l) ∧ torn_down(l) ∧ ledgered(l))
axiom F_LSE_05 (l : U) : (Iff (Eq (state l) lease.returned) (And (And (And (close_ok l) (merged l)) (torn_down l)) (ledgered l)))

-- [LSE-06] 押金上限
--   原文：count(active_leases) ≤ N
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_LSE_06 (active_leases N : U) : (uLe (count active_leases) N)
