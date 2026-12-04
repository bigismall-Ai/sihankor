/-
  自动生成：py/lean_sketch.py（勿手改）｜书：lease｜公式 14 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SClaim SContent SId SState : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom SClaim : Type
axiom SContent : Type
axiom SId : Type
axiom SState : Type

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom ahead : SId → SId → Nat
axiom base : SContent → SId
axiom branch : SContent → SId
axiom brief : SId → Prop
axiom cancel : SContent → Prop
axiom clean : SContent → Prop
axiom close_ok : SContent → Prop
axiom commits : SContent → List SClaim
axiom conflict : SContent → Prop
axiom consume : SContent → Prop
axiom count : List SClaim → Nat
axiom dispatch : SContent → Prop
axiom disposition : SContent → SId
axiom expired_set : SContent → List SClaim
axiom failure_circuit_max : SContent → Nat
axiom forbidden : SId → List SId
axiom has_done : SId → Prop
axiom has_forbidden : SId → Prop
axiom has_owns : SId → Prop
axiom hash : SContent → SContent
axiom holder : SContent → SId
axiom idem : SContent → Prod SId (Prod SContent SContent)
axiom is_commit : SId → Prop
axiom is_expired : SContent → Prop
axiom key : SContent → SContent
axiom lease.auto_clean : SId
axiom lease.cancelled : SState
axiom lease.clean : SId
axiom lease.human_decide : SId
axiom lease.master : SId
axiom lease.returned : SState
axiom lease.sealed : SState
axiom lease.stale : SState
axiom ledgered : SContent → Prop
axiom merged : SContent → Prop
axiom object_state : SContent → SState
axiom out_at : SId → SContent
axiom out_by : SId → SId → Prop
axiom owns : SId → List SId
axiom pos : SContent → SContent → Nat
axiom queue : SContent → Prop
axiom queued : SContent → SContent → Prop
axiom renewed : SContent → Prop
axiom replay : SContent → Prop
axiom scope : SContent → SId
axiom scratch : SId → SContent
axiom sealed_at : SContent → Nat
axiom seq : SContent → Nat
axiom settled : SContent → Prop
axiom stopped : SContent → Prop
axiom target : SContent → SContent
axiom torn_down : SContent → Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [LSE-01] 同支互斥
--   原文：∀ l . ∀ m . (l ≠ m ∧ branch(l) = branch(m)) → (object_state(l) = lease.returned ∨ object_state(m) = lease.returned)
axiom F_LSE_01 : (∀ l : SContent, (∀ m : SContent, ((And (Ne l m) (Eq (branch l) (branch m))) → (Or (Eq (object_state l) lease.returned) (Eq (object_state m) lease.returned)))))

-- [LSE-02] 基线钉死
--   原文：object_state(l) = lease.sealed → ∃ c . ∃ h . ∃ t . base(l) = c ∧ is_commit(c) ∧ holder(l) = h ∧ sealed_at(l) = t
axiom F_LSE_02 (l : SContent) : ((Eq (object_state l) lease.sealed) → (∃ c : SId, (∃ h : SId, (∃ t : Nat, (And (And (And (Eq (base l) c) (is_commit c)) (Eq (holder l) h)) (Eq (sealed_at l) t))))))

-- [LSE-03] 漂移即滞涨
--   原文：ahead(lease.master, base(l)) ≥ θ → object_state(l) = lease.stale
axiom F_LSE_03 (l : SContent) (θ : Nat) : (((ahead lease.master (base l)) ≥ θ) → (Eq (object_state l) lease.stale))

-- [LSE-04] 到期三态
--   原文：(object_state(l) = lease.stale ∧ ¬renewed(l)) → (is_expired(l) ∧ (disposition(l) = lease.auto_clean ∨ disposition(l) = lease.human_decide ∨ disposition(l) = lease.clean))
axiom F_LSE_04 (l : SContent) : ((And (Eq (object_state l) lease.stale) (Not (renewed l))) → (And (is_expired l) (Or (Or (Eq (disposition l) lease.auto_clean) (Eq (disposition l) lease.human_decide)) (Eq (disposition l) lease.clean))))

-- [LSE-05] 归还完整
--   原文：object_state(l) = lease.returned ⟺ (close_ok(l) ∧ merged(l) ∧ torn_down(l) ∧ ledgered(l))
axiom F_LSE_05 (l : SContent) : (Iff (Eq (object_state l) lease.returned) (And (And (And (close_ok l) (merged l)) (torn_down l)) (ledgered l)))

-- [LSE-06] 押金上限
--   原文：count(active_leases) ≤ N
axiom F_LSE_06 (active_leases : List SClaim) (N : Nat) : ((count active_leases) ≤ N)

-- [LSE-07] 排队序律
--   原文：queue(k) ⟺ (∀ x . ∀ y . queued(k, x) ∧ queued(k, y) ∧ seq(x) < seq(y) → pos(k, x) < pos(k, y)) ∧ (∀ x . cancel(x) ∧ key(x) = k → seq(x) > seq(target(x)))
axiom F_LSE_07 (k : SContent) : (Iff (queue k) (And (∀ x : SContent, (∀ y : SContent, ((And (And (queued k x) (queued k y)) ((seq x) < (seq y))) → ((pos k x) < (pos k y))))) (∀ x : SContent, ((And (cancel x) (Eq (key x) k)) → ((seq x) > (seq (target x)))))))

-- [LSE-08] 恰好一次消费
--   原文：consume(op) ⟺ (idem(op) = (scope(op), key(op), hash(op))) ∧ ((settled(op) ∧ (replay(op) ∨ conflict(op))) ∨ (¬settled(op) ∧ is_expired(op) ∧ dispatch(op)))
axiom F_LSE_08 (op : SContent) : (Iff (consume op) (And (Eq (idem op) (Prod.mk (scope op) (Prod.mk (key op) (hash op)))) (Or (And (settled op) (Or (replay op) (conflict op))) (And (And (Not (settled op)) (is_expired op)) (dispatch op)))))

-- [LSE-09] 派工三段齐
--   原文：brief(b) → has_owns(b) ∧ has_forbidden(b) ∧ has_done(b)
axiom F_LSE_09 (b : SId) : ((brief b) → (And (And (has_owns b) (has_forbidden b)) (has_done b)))

-- [LSE-10] 写域两两不交
--   原文：∀ x . ∀ y . x ≠ y → ((∀ z . z ∈ owns(x) → z ∉ owns(y)) ∧ (∀ z . z ∈ owns(x) → z ∉ forbidden(y)))
axiom F_LSE_10 : (∀ x : SId, (∀ y : SId, ((Ne x y) → (And (∀ z : SId, ((z ∈ (owns x)) → (¬ (z ∈ (owns y))))) (∀ z : SId, ((z ∈ (owns x)) → (¬ (z ∈ (forbidden y)))))))))

-- [LSE-11] 每代理专属 scratch 位
--   原文：∀ x . ∃ s . scratch(x) = s ∧ (∀ y . y ≠ x → s ≠ scratch(y))
axiom F_LSE_11 : (∀ x : SId, (∃ s : SContent, (And (Eq (scratch x) s) (∀ y : SId, ((Ne y x) → (Ne s (scratch y)))))))

-- [LSE-12] 过程性产出必落 scratch 位
--   原文：∀ o . ∀ x . out_by(o, x) → out_at(o) = scratch(x)
axiom F_LSE_12 : (∀ o : SId, (∀ x : SId, ((out_by o x) → (Eq (out_at o) (scratch x)))))

-- [LSE-13] 派工失败熔断
--   原文：dispatch(b) → count(expired_set(b)) < failure_circuit_max(b)
axiom F_LSE_13 (b : SContent) : ((dispatch b) → ((count (expired_set b)) < (failure_circuit_max b)))

-- [LSE-14] 正规取消
--   原文：cancel(l) → (object_state(l) = lease.cancelled ∧ count(commits(l)) = 0 ∧ clean(l) ∧ stopped(l))
axiom F_LSE_14 (l : SContent) : ((cancel l) → (And (And (And (Eq (object_state l) lease.cancelled) (Eq (count (commits l)) 0)) (clean l)) (stopped l)))
