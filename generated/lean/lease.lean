/-
  自动生成：py/lean_sketch.py（勿手改）｜书：lease｜公式 14 条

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

  本册改写/降级 6 处（逐条注释在公理上方）：
    · LSE-03：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · LSE-06：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · LSE-07：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
    · LSE-08：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
    · LSE-13：算子 `<` 在论域上不可见，译作桩 `uLt`（只保元数）
    · LSE-14：数字字面量经 `uNum` 进论域（U 里没有原生数）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom uNum : Nat → U
axiom Pair : U → U → U
axiom uLe : U → U → Prop
axiom uGe : U → U → Prop
axiom uLt : U → U → Prop
axiom uGt : U → U → Prop

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom ahead : U → U → U
axiom base : U → U
axiom branch : U → U
axiom brief : U → Prop
axiom cancel : U → Prop
axiom clean : U → Prop
axiom close_ok : U → Prop
axiom commits : U → U
axiom conflict : U → Prop
axiom consume : U → Prop
axiom count : U → U
axiom dispatch : U → Prop
axiom disposition : U → U
axiom expired_set : U → U
axiom failure_circuit_max : U → U
axiom forbidden : U → U
axiom has_done : U → Prop
axiom has_forbidden : U → Prop
axiom has_owns : U → Prop
axiom hash : U → U
axiom holder : U → U
axiom idem : U → U
axiom is_commit : U → Prop
axiom is_expired : U → Prop
axiom key : U → U
axiom lease.auto_clean : U
axiom lease.cancelled : U
axiom lease.clean : U
axiom lease.human_decide : U
axiom lease.master : U
axiom lease.returned : U
axiom lease.sealed : U
axiom lease.stale : U
axiom ledgered : U → Prop
axiom merged : U → Prop
axiom object_state : U → U
axiom out_at : U → U
axiom out_by : U → U → Prop
axiom owns : U → U
axiom pos : U → U → U
axiom queue : U → Prop
axiom queued : U → U → Prop
axiom renewed : U → Prop
axiom replay : U → Prop
axiom scope : U → U
axiom scratch : U → U
axiom sealed_at : U → U
axiom seq : U → U
axiom settled : U → Prop
axiom stopped : U → Prop
axiom target : U → U
axiom torn_down : U → Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [LSE-01] 同支互斥
--   原文：∀ l . ∀ m . (l ≠ m ∧ branch(l) = branch(m)) → (object_state(l) = lease.returned ∨ object_state(m) = lease.returned)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_01 : (∀ l : U, (∀ m : U, ((And (Ne l m) (Eq (branch l) (branch m))) → (Or (Eq (object_state l) lease.returned) (Eq (object_state m) lease.returned)))))

-- [LSE-02] 基线钉死
--   原文：object_state(l) = lease.sealed → ∃ c . ∃ h . ∃ t . base(l) = c ∧ is_commit(c) ∧ holder(l) = h ∧ sealed_at(l) = t
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_02 (l : U) : ((Eq (object_state l) lease.sealed) → (∃ c : U, (∃ h : U, (∃ t : U, (And (And (And (Eq (base l) c) (is_commit c)) (Eq (holder l) h)) (Eq (sealed_at l) t))))))

-- [LSE-03] 漂移即滞涨
--   原文：ahead(lease.master, base(l)) ≥ θ → object_state(l) = lease.stale
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_03 (l θ : U) : ((uGe (ahead lease.master (base l)) θ) → (Eq (object_state l) lease.stale))

-- [LSE-04] 到期三态
--   原文：(object_state(l) = lease.stale ∧ ¬renewed(l)) → (is_expired(l) ∧ (disposition(l) = lease.auto_clean ∨ disposition(l) = lease.human_decide ∨ disposition(l) = lease.clean))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_04 (l : U) : ((And (Eq (object_state l) lease.stale) (Not (renewed l))) → (And (is_expired l) (Or (Or (Eq (disposition l) lease.auto_clean) (Eq (disposition l) lease.human_decide)) (Eq (disposition l) lease.clean))))

-- [LSE-05] 归还完整
--   原文：object_state(l) = lease.returned ⟺ (close_ok(l) ∧ merged(l) ∧ torn_down(l) ∧ ledgered(l))
axiom F_LSE_05 (l : U) : (Iff (Eq (object_state l) lease.returned) (And (And (And (close_ok l) (merged l)) (torn_down l)) (ledgered l)))

-- [LSE-06] 押金上限
--   原文：count(active_leases) ≤ N
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_LSE_06 (active_leases N : U) : (uLe (count active_leases) N)

-- [LSE-07] 排队序律
--   原文：queue(k) ⟺ (∀ x . queued(k, x) → pos(k, x) = seq(x)) ∧ (∀ x . cancel(x) → seq(x) > seq(target(x)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
--   注：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
axiom F_LSE_07 (k : U) : (Iff (queue k) (And (∀ x : U, ((queued k x) → (Eq (pos k x) (seq x)))) (∀ x : U, ((cancel x) → (uGt (seq x) (seq (target x)))))))

-- [LSE-08] 恰好一次消费
--   原文：consume(op) ⟺ (idem(op) = (scope(op), key(op), hash(op))) ∧ ((settled(op) ∧ (replay(op) ∨ conflict(op))) ∨ (¬settled(op) ∧ is_expired(op) ∧ dispatch(op)))
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
axiom F_LSE_08 (op : U) : (Iff (consume op) (And (Eq (idem op) (Pair (scope op) (Pair (key op) (hash op)))) (Or (And (settled op) (Or (replay op) (conflict op))) (And (And (Not (settled op)) (is_expired op)) (dispatch op)))))

-- [LSE-09] 派工三段齐
--   原文：brief(b) → has_owns(b) ∧ has_forbidden(b) ∧ has_done(b)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_09 (b : U) : ((brief b) → (And (And (has_owns b) (has_forbidden b)) (has_done b)))

-- [LSE-10] 写域两两不交
--   原文：∀ x . ∀ y . x ≠ y → ((∀ z . z ∈ owns(x) → z ∉ owns(y)) ∧ (∀ z . z ∈ owns(x) → z ∉ forbidden(y)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_10 : (∀ x : U, (∀ y : U, ((Ne x y) → (And (∀ z : U, ((Mem z (owns x)) → (Not (Mem z (owns y))))) (∀ z : U, ((Mem z (owns x)) → (Not (Mem z (forbidden y)))))))))

-- [LSE-11] 每代理专属 scratch 位
--   原文：∀ x . ∃ s . scratch(x) = s ∧ (∀ y . y ≠ x → s ≠ scratch(y))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_11 : (∀ x : U, (∃ s : U, (And (Eq (scratch x) s) (∀ y : U, ((Ne y x) → (Ne s (scratch y)))))))

-- [LSE-12] 过程性产出必落 scratch 位
--   原文：∀ o . ∀ x . out_by(o, x) → out_at(o) = scratch(x)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_12 : (∀ o : U, (∀ x : U, ((out_by o x) → (Eq (out_at o) (scratch x)))))

-- [LSE-13] 派工失败熔断
--   原文：dispatch(b) → count(expired_set(b)) < failure_circuit_max(b)
--   注：算子 `<` 在论域上不可见，译作桩 `uLt`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_13 (b : U) : ((dispatch b) → (uLt (count (expired_set b)) (failure_circuit_max b)))

-- [LSE-14] 正规取消
--   原文：cancel(l) → (object_state(l) = lease.cancelled ∧ count(commits(l)) = 0 ∧ clean(l) ∧ stopped(l))
--   注：数字字面量经 `uNum` 进论域（U 里没有原生数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_LSE_14 (l : U) : ((cancel l) → (And (And (And (Eq (object_state l) lease.cancelled) (Eq (count (commits l)) (uNum 0))) (clean l)) (stopped l)))
