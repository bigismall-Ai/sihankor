/-
  自动生成：py/lean_sketch.py（勿手改）｜书：tide-transaction｜公式 38 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。
  本册 coercion 1 次（id→content，引用被取值）；用过转换的公式：GRA-03。

  类型层零件（真类型，不是桩）：
    SContent SId SState : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom SContent : Type
axiom SId : Type
axiom SState : Type
axiom coerce_id_content : SId → SContent
noncomputable instance : Coe SId SContent := ⟨coerce_id_content⟩

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom Affect : SId → List SId
axiom G : List SId
axiom G_imp : List SId
axiom G_orch : List SId
axiom G_prov : List SId
axiom L : List SContent
axiom L0 : List SContent
axiom L1 : List SContent
axiom L_after : SId → List SContent
axiom L_before : SId → List SContent
axiom Reach : List SId
axiom Registry : List SId
axiom Tide : SId → SContent
axiom accept : SId → Prop
axiom acyclic : List SId → Prop
axiom after : SId → SId → SId
axiom audit.process : SId
axiom audit.run : SId → Prop
axiom audit_ok : Prop
axiom catalog : SId → List SContent
axiom closed.test : SId → Prop
axiom closed.value : List SId
axiom closure : List SId → SId → List SId
axiom commit : SId → SContent
axiom consumed : SId → SContent
axiom count : {α : Type} → List α → Nat
axiom cycle : List SId → Prop
axiom dag : List SId → Prop
axiom dead : SId → Prop
axiom derived : SContent → SContent → Prop
axiom derived_from : SId → SId → Prop
axiom derived_value : SContent → SContent → SContent
axiom devices : SId → List SId
axiom ebb.all : SId → List SContent
axiom ebb.check : SId → SContent
axiom ebb.record : SId → SId → SContent → Prop → SContent
axiom edge : SId → SId → Prop
axiom edge.all : {α : Type} → α → List SId
axiom flow.all : SId → List SContent
axiom flow.record : SId → SId → SContent → SContent
axiom u_fold : List SContent → SContent → List SId  -- 原 fold
axiom full : SId → SContent
axiom gloss_of : SId → SContent
axiom handwritten : SId → Prop
axiom hash : SContent → SContent
axiom hash_ok : SId → Prop
axiom hidden : SId → Prop
axiom idempotent : SId → Prop
axiom object_state : SContent → SState
axiom orphan : SId → Prop
axiom out : SId → SContent
axiom paired : SId → Prop
axiom pass_all : SId → Prop
axiom plan_cyclic : SId → Prop
axiom pure : SId → Prop
axiom ran_checks : SId → List SContent
axiom readonly : SId → Prop
axiom recompute_count : SId → Nat
axiom recompute_trace : SId → SContent
axiom repo.commit : SId → Prop
axiom reverse : SContent → List SId → Prop
axiom rollback : SId → SContent
axiom serialize : List SContent → SContent
axiom signoff.packet : SId → SContent
axiom signoff.signed : SContent → Prop
axiom slice : List SContent → SId → SContent
axiom stale.value : SId → SContent
axiom stored : SId → Prop
axiom tide.run : SId → SContent
axiom tide_reject : SId → Prop
axiom version_of : SId → SContent
axiom wave : SContent → SContent → Prop
axiom witnessed : SId → Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [GRA-01] 三族一张图
--   原文：G = G_imp ∪ G_orch ∪ G_prov
axiom F_GRA_01 : (Eq G ((G_imp ++ G_orch) ++ G_prov))

-- [GRA-02] 血缘出自账本
--   原文：G_prov = fold(L, invocation)
axiom F_GRA_02 (invocation : SContent) : (Eq G_prov (u_fold L invocation))

-- [GRA-03] 不存倒表
--   原文：¬∃ r . stored(r) ∧ reverse(r, G)
axiom F_GRA_03 : (Not (∃ r : SId, (And (stored r) (reverse r G))))

-- [GRA-04] 锁死无环
--   原文：plan_cyclic(plan) → tide_reject(plan) ∧ acyclic(G)
axiom F_GRA_04 (plan : SId) : ((plan_cyclic plan) → (And (tide_reject plan) (acyclic G)))

-- [GRA-06] 有环
--   原文：cycle(G) ⟺ ∃ x . ∃ y . edge(x, y) ∧ y ∈ closure(G, x)
axiom F_GRA_06 : (Iff (cycle G) (∃ x : SId, (∃ y : SId, (And (edge x y) (y ∈ (closure G x))))))

-- [GRA-07] 无环
--   原文：acyclic(G) ⟺ ¬cycle(G)
axiom F_GRA_07 : (Iff (acyclic G) (Not (cycle G)))

-- [GRA-08] 三族无环
--   原文：dag(G) ⟺ acyclic(G) ∧ ¬cycle(G_orch) ∧ ¬cycle(G_imp) ∧ ¬cycle(G_prov)
axiom F_GRA_08 : (Iff (dag G) (And (And (And (acyclic G) (Not (cycle G_orch))) (Not (cycle G_imp))) (Not (cycle G_prov))))

-- [GRA-10] 血缘认上游
--   原文：derived_from(d, x) ⟺ d ∈ closure(G_prov, x)
axiom F_GRA_10 (d x : SId) : (Iff (derived_from d x) (d ∈ (closure G_prov x)))

-- [GRA-12] 判退
--   原文：tide_reject(x) ⟺ Tide(x) = rollback(x)
axiom F_GRA_12 (x : SId) : (Iff (tide_reject x) (Eq (Tide x) (rollback x)))

-- [TID-01] 波及面
--   原文：Affect(x) = closure(G, x)
axiom F_TID_01 (x : SId) : (Eq (Affect x) (closure G x))

-- [TID-02] 哈希门控
--   原文：wave(u, v) ⟺ hash(v) ≠ hash(u)
axiom F_TID_02 (u v : SContent) : (Iff (wave u v) (Ne (hash v) (hash u)))

-- [TID-03] 息入账
--   原文：flow.record(p, u, out(p)) ∈ L
axiom F_TID_03 (p u : SId) : ((flow.record p u (out p)) ∈ L)

-- [TID-04] 消回执
--   原文：ebb.record(u, p, consumed(u), accept(u)) ∈ L
axiom F_TID_04 (u p : SId) : ((ebb.record u p (consumed u) (accept u)) ∈ L)

-- [TID-05] 闭合三条件
--   原文：closed.test(x) ⟺ paired(x) ∧ hash_ok(x) ∧ pass_all(x)
axiom F_TID_05 (x : SId) : (Iff (closed.test x) (And (And (paired x) (hash_ok x)) (pass_all x)))

-- [TID-06] 全成或全退
--   原文：(closed.test(x) → Tide(x) = commit(x)) ∧ (¬closed.test(x) → Tide(x) = rollback(x))
axiom F_TID_06 (x : SId) : (And ((closed.test x) → (Eq (Tide x) (commit x))) ((Not (closed.test x)) → (Eq (Tide x) (rollback x))))

-- [TID-07] 账本可判闭合
--   原文：closed.value = fold(L, closure_check)
axiom F_TID_07 (closure_check : SContent) : (Eq closed.value (u_fold L closure_check))

-- [TID-08] 手写不上游
--   原文：handwritten(x) → ¬∃ d . derived_from(d, x)
axiom F_TID_08 (x : SId) : ((handwritten x) → (Not (∃ d : SId, (derived_from d x))))

-- [TID-09] 收下即对上
--   原文：accept(e) ⟺ hash(consumed(e)) = hash(out(e))
axiom F_TID_09 (e : SId) : (Iff (accept e) (Eq (hash (consumed e)) (hash (out e))))

-- [TID-10] 一涨一落成对
--   原文：paired(x) ⟺ ∀ p . ∀ u . p ∈ closure(G, x) → (flow.record(p, u, out(p)) ∈ L → ebb.record(u, p, consumed(u), accept(u)) ∈ L)
axiom F_TID_10 (x : SId) : (Iff (paired x) (∀ p : SId, (∀ u : SId, ((p ∈ (closure G x)) → (((flow.record p u (out p)) ∈ L) → ((ebb.record u p (consumed u) (accept u)) ∈ L))))))

-- [TID-11] 边上全收
--   原文：hash_ok(x) ⟺ ∀ e . e ∈ edge.all(x) → accept(e)
axiom F_TID_11 (x : SId) : (Iff (hash_ok x) (∀ e : SId, ((e ∈ (edge.all x)) → (accept e))))

-- [TID-12] 重算全过
--   原文：pass_all(x) ⟺ ∀ u . u ∈ closure(G, x) → hash(recompute_trace(u)) = hash(out(u))
axiom F_TID_12 (x : SId) : (Iff (pass_all x) (∀ u : SId, ((u ∈ (closure G x)) → (Eq (hash (recompute_trace u)) (hash (out u))))))

-- [TID-14] 跑一次潮
--   原文：tide.run(x) = Tide(x)
axiom F_TID_14 (x : SId) : (Eq (tide.run x) (Tide x))

-- [THM-01] 一涨一落
--   原文：dag(G) → (count(flow.all(x)) + count(ebb.all(x)) = 2 * count(edge.all(closure(G, x))) ∧ ∀ u . u ∈ closure(G, x) → recompute_count(u) ≤ 1)
axiom F_THM_01 (x : SId) : ((dag G) → (And (Eq ((count (flow.all x)) + (count (ebb.all x))) (2 * (count (edge.all (closure G x))))) (∀ u : SId, ((u ∈ (closure G x)) → ((recompute_count u) ≤ 1)))))

-- [THM-02] 增量即全量
--   原文：object_state(tide.run(x)) = object_state(full(x))
axiom F_THM_02 (x : SId) : (Eq (object_state (tide.run x)) (object_state (full x)))

-- [THM-03] 失败的潮无痕
--   原文：(¬closed.test(x) → hash(serialize(L_after(x))) = hash(serialize(L_before(x)))) ∧ stale.value(x) = derived_value(gloss_of(x), version_of(x))
axiom F_THM_03 (x : SId) : (And ((Not (closed.test x)) → (Eq (hash (serialize (L_after x))) (hash (serialize (L_before x))))) (Eq (stale.value x) (derived_value (gloss_of x) (version_of x))))

-- [THM-04] 纯性传播
--   原文：pure(C) ⟺ ∀ d . d ∈ devices(C) → pure(d)
axiom F_THM_04 (C : SId) : (Iff (pure C) (∀ d : SId, ((d ∈ (devices C)) → (pure d))))

-- [AUD-01] 大潮只看
--   原文：readonly(audit.process) ∧ idempotent(audit.process)
axiom F_AUD_01 : (And (readonly audit.process) (idempotent audit.process))

-- [AUD-02] 结构孤儿
--   原文：orphan(i) ⟺ i ∈ Registry ∧ i ∉ Reach
axiom F_AUD_02 (i : SId) : (Iff (orphan i) (And (i ∈ Registry) (¬ (i ∈ Reach))))

-- [AUD-03] 死边
--   原文：dead(e) ⟺ e ∈ G_orch ∧ ¬witnessed(e)
axiom F_AUD_03 (e : SId) : (Iff (dead e) (And (e ∈ G_orch) (Not (witnessed e))))

-- [AUD-04] 隐边
--   原文：hidden(e) ⟺ ebb.check(e) ∈ L ∧ ¬(e ∈ G)
axiom F_AUD_04 (e : SId) : (Iff (hidden e) (And ((ebb.check e) ∈ L) (Not (e ∈ G))))

-- [AUD-05] 双向对齐
--   原文：audit_ok ⟺ ∀ i . i ∈ Registry → witnessed(i) ∧ ∀ e . ebb.check(e) ∈ L → e ∈ G
axiom F_AUD_05 : (Iff audit_ok (∀ i : SId, ((i ∈ Registry) → (And (witnessed i) (∀ e : SId, (((ebb.check e) ∈ L) → (e ∈ G)))))))

-- [AUD-06] 只看不改
--   原文：readonly(x) ⟺ hash(slice(L0, x)) = hash(slice(L1, x))
axiom F_AUD_06 (x : SId) : (Iff (readonly x) (Eq (hash (slice L0 x)) (hash (slice L1 x))))

-- [AUD-07] 跑两遍一个样
--   原文：idempotent(x) ⟺ after(x, x) = x
axiom F_AUD_07 (x : SId) : (Iff (idempotent x) (Eq (after x x) x))

-- [AUD-08] 审一次
--   原文：audit.run(x) ⟺ readonly(x) ∧ idempotent(x)
axiom F_AUD_08 (x : SId) : (Iff (audit.run x) (And (readonly x) (idempotent x)))

-- [AUD-10] 跑过
--   原文：witnessed(x) ⟺ ∃ u . flow.record(x, u, out(x)) ∈ L
axiom F_AUD_10 (x : SId) : (Iff (witnessed x) (∃ u : SId, ((flow.record x u (out x)) ∈ L)))

-- [GRA-13] 陈旧即版本不等
--   原文：derived(g, v) ⟺ g ≠ v
axiom F_GRA_13 (g v : SContent) : (Iff (derived g v) (Ne g v))

-- [GRA-14] 提交须带签核包
--   原文：∀ c . repo.commit(c) → signoff.signed(signoff.packet(c))
axiom F_GRA_14 : (∀ c : SId, ((repo.commit c) → (signoff.signed (signoff.packet c))))

-- [AUD-11] 检查目录闭集
--   原文：ran_checks(sc) ⊆ catalog(sc) ∧ catalog(sc) ⊆ ran_checks(sc)
axiom F_AUD_11 (sc : SId) : (And (∀ sub1 : SContent, (sub1 ∈ (ran_checks sc) → sub1 ∈ (catalog sc))) (∀ sub2 : SContent, (sub2 ∈ (catalog sc) → sub2 ∈ (ran_checks sc))))
