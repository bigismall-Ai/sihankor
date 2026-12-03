/-
  自动生成：py/lean_sketch.py（勿手改）｜书：tide-transaction｜公式 38 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）；本册整册仍 fallback（1 条公式定不了类型）。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  混排：2 条公式出真类型（其中 1 条经 id→content coercion），其符号住 `Coerced` 命名空间；其余公式仍走旧译法（U 侧同名符号不混排）。
  本册 coercion 1 次；用过转换的公式：GRA-03。
  本册降级 7 处（只计仍走旧译法的公式，逐条注释在公理上方）：
    · GRA-01：算子 `∪` 在论域上不可见，译作桩 `uUnion`（只保元数）
    · TID-04：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
    · TID-10：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
    · THM-01：算子 `+` 在论域上不可见，译作桩 `uAdd`（只保元数）
    · THM-01：数字字面量经 `uNum` 进论域（U 里没有原生数）
    · THM-01：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
    · THM-01：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）

  骨架零件（旧译法侧，只保类型，不表达语义）：
    U : Type｜Mem Subset : U → U → Prop｜uNum Pair boolOf uBool｜uAdd…uGt
-/

set_option autoImplicit false

-- ── 骨架零件（旧译法侧）────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom uNum : Nat → U
axiom boolOf : Prop → U
axiom uAdd : U → U → U
axiom uMul : U → U → U
axiom uUnion : U → U → U
axiom uLe : U → U → Prop

-- ── 旧译法符号表（U 侧）───────────────────────────────────
axiom Affect : U → U
axiom G : U
axiom G_imp : U
axiom G_orch : U
axiom G_prov : U
axiom L : U
axiom L0 : U
axiom L1 : U
axiom Reach : U
axiom Registry : U
axiom Tide : U → U
axiom accept : U → Prop
axiom acyclic : U → Prop
axiom after : U → U → U
axiom audit.process : U
axiom audit.run : U → Prop
axiom audit_ok : Prop
axiom catalog : U → U
axiom closed.test : U → Prop
axiom closed.value : U
axiom closure : U → U → U
axiom commit : U → U
axiom consumed : U → U
axiom count : U → U
axiom cycle : U → Prop
axiom dag : U → Prop
axiom dead : U → Prop
axiom derived : U → U → Prop
axiom derived_from : U → U → Prop
axiom derived_value : U → U → U
axiom devices : U → U
axiom ebb.all : U
axiom ebb.check : U → U
axiom ebb.record : U → U → U → U → U
axiom edge : U → U → Prop
axiom edge.all : U → U
axiom flow.all : U
axiom flow.record : U → U → U → U
axiom u_fold : U → U → U  -- 原 fold
axiom handwritten : U → Prop
axiom hash : U → U
axiom hash_ok : U → Prop
axiom hidden : U → Prop
axiom idempotent : U → Prop
axiom orphan : U → Prop
axiom out : U → U
axiom paired : U → Prop
axiom pass_all : U → Prop
axiom plan_cyclic : U → Prop
axiom pure : U → Prop
axiom ran_checks : U → U
axiom readonly : U → Prop
axiom recompute_count : U → U
axiom recompute_trace : U → U
axiom repo.commit : U → Prop
axiom rollback : U → U
axiom serialize : U → U
axiom signoff.packet : U → U
axiom signoff.signed : U → Prop
axiom slice : U → U → U
axiom stale.value : U
axiom tide.run : U → U
axiom tide_reject : U → Prop
axiom wave : U → U → Prop
axiom witnessed : U → Prop

-- ── 真类型零件（core/law/sorts.toml）──────────────────────
axiom SContent : Type
axiom SId : Type
axiom SState : Type
axiom coerce_id_content : SId → SContent
noncomputable instance : Coe SId SContent := ⟨coerce_id_content⟩

-- ── 真类型符号（Coerced 命名空间，与 U 侧隔离）─────────────
namespace Coerced
axiom G : List SId
axiom full : SId → SContent
axiom object_state : SContent → SState
axiom reverse : SContent → List SId → Prop
axiom stored : SId → Prop
axiom tide.run : SId → SContent
end Coerced

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [GRA-01] 三族一张图
--   原文：G = G_imp ∪ G_orch ∪ G_prov
--   注：算子 `∪` 在论域上不可见，译作桩 `uUnion`（只保元数）
axiom F_GRA_01 : (Eq G (uUnion (uUnion G_imp G_orch) G_prov))

-- [GRA-02] 血缘出自账本
--   原文：G_prov = fold(L, invocation)
--   注：`fold` 是 Lean 先占名，译作 `u_fold`
axiom F_GRA_02 (invocation : U) : (Eq G_prov (u_fold L invocation))

-- [GRA-03] 不存倒表（真类型，经 coercion）
--   原文：¬∃ r . stored(r) ∧ reverse(r, G)
--   注：coercion id→content（reverse 的实参）
axiom F_GRA_03 : (Not (∃ r : SId, (And (Coerced.stored r) (Coerced.reverse r Coerced.G))))

-- [GRA-04] 锁死无环
--   原文：plan_cyclic(plan) → tide_reject(plan) ∧ acyclic(G)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_GRA_04 (plan : U) : ((plan_cyclic plan) → (And (tide_reject plan) (acyclic G)))

-- [GRA-06] 有环
--   原文：cycle(G) ⟺ ∃ x . ∃ y . edge(x, y) ∧ y ∈ closure(G, x)
axiom F_GRA_06 : (Iff (cycle G) (∃ x : U, (∃ y : U, (And (edge x y) (Mem y (closure G x))))))

-- [GRA-07] 无环
--   原文：acyclic(G) ⟺ ¬cycle(G)
axiom F_GRA_07 : (Iff (acyclic G) (Not (cycle G)))

-- [GRA-08] 三族无环
--   原文：dag(G) ⟺ acyclic(G) ∧ ¬cycle(G_orch) ∧ ¬cycle(G_imp) ∧ ¬cycle(G_prov)
axiom F_GRA_08 : (Iff (dag G) (And (And (And (acyclic G) (Not (cycle G_orch))) (Not (cycle G_imp))) (Not (cycle G_prov))))

-- [GRA-10] 血缘认上游
--   原文：derived_from(d, x) ⟺ d ∈ closure(G_prov, x)
axiom F_GRA_10 (d x : U) : (Iff (derived_from d x) (Mem d (closure G_prov x)))

-- [GRA-12] 判退
--   原文：tide_reject(x) ⟺ Tide(x) = rollback(x)
axiom F_GRA_12 (x : U) : (Iff (tide_reject x) (Eq (Tide x) (rollback x)))

-- [TID-01] 波及面
--   原文：Affect(x) = closure(G, x)
axiom F_TID_01 (x : U) : (Eq (Affect x) (closure G x))

-- [TID-02] 哈希门控
--   原文：wave(u, v) ⟺ hash(v) ≠ hash(u)
axiom F_TID_02 (u v : U) : (Iff (wave u v) (Ne (hash v) (hash u)))

-- [TID-03] 息入账
--   原文：flow.record(p, u, out(p)) ∈ L
axiom F_TID_03 (p u : U) : (Mem (flow.record p u (out p)) L)

-- [TID-04] 消回执
--   原文：ebb.record(u, p, consumed(u), accept(u)) ∈ L
--   注：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
axiom F_TID_04 (u p : U) : (Mem (ebb.record u p (consumed u) (boolOf (accept u))) L)

-- [TID-05] 闭合三条件
--   原文：closed.test(x) ⟺ paired(x) ∧ hash_ok(x) ∧ pass_all(x)
axiom F_TID_05 (x : U) : (Iff (closed.test x) (And (And (paired x) (hash_ok x)) (pass_all x)))

-- [TID-06] 全成或全退
--   原文：(closed.test(x) → Tide(x) = commit(x)) ∧ (¬closed.test(x) → Tide(x) = rollback(x))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_TID_06 (x : U) : (And ((closed.test x) → (Eq (Tide x) (commit x))) ((Not (closed.test x)) → (Eq (Tide x) (rollback x))))

-- [TID-07] 账本可判闭合
--   原文：closed.value = fold(L, closure_check)
--   注：`fold` 是 Lean 先占名，译作 `u_fold`
axiom F_TID_07 (closure_check : U) : (Eq closed.value (u_fold L closure_check))

-- [TID-08] 手写不上游
--   原文：handwritten(x) → ¬∃ d . derived_from(d, x)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_TID_08 (x : U) : ((handwritten x) → (Not (∃ d : U, (derived_from d x))))

-- [TID-09] 收下即对上
--   原文：accept(e) ⟺ hash(consumed(e)) = hash(out(e))
axiom F_TID_09 (e : U) : (Iff (accept e) (Eq (hash (consumed e)) (hash (out e))))

-- [TID-10] 一涨一落成对
--   原文：paired(x) ⟺ ∀ p . ∀ u . p ∈ closure(G, x) → (flow.record(p, u, out(p)) ∈ L → ebb.record(u, p, consumed(u), accept(u)) ∈ L)
--   注：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_TID_10 (x : U) : (Iff (paired x) (∀ p : U, (∀ u : U, ((Mem p (closure G x)) → ((Mem (flow.record p u (out p)) L) → (Mem (ebb.record u p (consumed u) (boolOf (accept u))) L))))))

-- [TID-11] 边上全收
--   原文：hash_ok(x) ⟺ ∀ e . e ∈ edge.all(x) → accept(e)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_TID_11 (x : U) : (Iff (hash_ok x) (∀ e : U, ((Mem e (edge.all x)) → (accept e))))

-- [TID-12] 重算全过
--   原文：pass_all(x) ⟺ ∀ u . u ∈ closure(G, x) → hash(recompute_trace(u)) = hash(out(u))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_TID_12 (x : U) : (Iff (pass_all x) (∀ u : U, ((Mem u (closure G x)) → (Eq (hash (recompute_trace u)) (hash (out u))))))

-- [TID-14] 跑一次潮
--   原文：tide.run(x) = Tide(x)
axiom F_TID_14 (x : U) : (Eq (tide.run x) (Tide x))

-- [THM-01] 一涨一落
--   原文：dag(G) → count(flow.all) + count(ebb.all) = 2 * count(edge.all(G)) ∧ recompute_count(u) ≤ 1
--   注：算子 `+` 在论域上不可见，译作桩 `uAdd`（只保元数）
--   注：数字字面量经 `uNum` 进论域（U 里没有原生数）
--   注：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_THM_01 (u : U) : ((dag G) → (And (Eq (uAdd (count flow.all) (count ebb.all)) (uMul (uNum 2) (count (edge.all G)))) (uLe (recompute_count u) (uNum 1))))

-- [THM-02] 增量即全量（真类型）
--   原文：object_state(tide.run(x)) = object_state(full(x))
axiom F_THM_02 (x : SId) : (Eq (Coerced.object_state (Coerced.tide.run x)) (Coerced.object_state (Coerced.full x)))

-- [THM-03] 失败的潮无痕
--   原文：¬closed.test(x) → hash(serialize(L1)) = hash(serialize(L0)) ∧ stale.value = derived_value(gloss, version)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_THM_03 (x gloss version : U) : ((Not (closed.test x)) → (And (Eq (hash (serialize L1)) (hash (serialize L0))) (Eq stale.value (derived_value gloss version))))

-- [THM-04] 纯性传播
--   原文：pure(C) ⟺ ∀ d . d ∈ devices(C) → pure(d)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_THM_04 (C : U) : (Iff (pure C) (∀ d : U, ((Mem d (devices C)) → (pure d))))

-- [AUD-01] 大潮只看
--   原文：readonly(audit.process) ∧ idempotent(audit.process)
axiom F_AUD_01 : (And (readonly audit.process) (idempotent audit.process))

-- [AUD-02] 结构孤儿
--   原文：orphan(i) ⟺ i ∈ Registry ∧ i ∉ Reach
axiom F_AUD_02 (i : U) : (Iff (orphan i) (And (Mem i Registry) (Not (Mem i Reach))))

-- [AUD-03] 死边
--   原文：dead(e) ⟺ e ∈ G_orch ∧ ¬witnessed(e)
axiom F_AUD_03 (e : U) : (Iff (dead e) (And (Mem e G_orch) (Not (witnessed e))))

-- [AUD-04] 隐边
--   原文：hidden(e) ⟺ ebb.check(e) ∈ L ∧ ¬(e ∈ G)
axiom F_AUD_04 (e : U) : (Iff (hidden e) (And (Mem (ebb.check e) L) (Not (Mem e G))))

-- [AUD-05] 双向对齐
--   原文：audit_ok ⟺ ∀ i . i ∈ Registry → witnessed(i) ∧ ∀ e . ebb.check(e) ∈ L → e ∈ G
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AUD_05 : (Iff audit_ok (∀ i : U, ((Mem i Registry) → (And (witnessed i) (∀ e : U, ((Mem (ebb.check e) L) → (Mem e G)))))))

-- [AUD-06] 只看不改
--   原文：readonly(x) ⟺ hash(slice(L0, x)) = hash(slice(L1, x))
axiom F_AUD_06 (x : U) : (Iff (readonly x) (Eq (hash (slice L0 x)) (hash (slice L1 x))))

-- [AUD-07] 跑两遍一个样
--   原文：idempotent(x) ⟺ after(x, x) = x
axiom F_AUD_07 (x : U) : (Iff (idempotent x) (Eq (after x x) x))

-- [AUD-08] 审一次
--   原文：audit.run(x) ⟺ readonly(x) ∧ idempotent(x)
axiom F_AUD_08 (x : U) : (Iff (audit.run x) (And (readonly x) (idempotent x)))

-- [AUD-10] 跑过
--   原文：witnessed(x) ⟺ ∃ u . flow.record(x, u, out(x)) ∈ L
axiom F_AUD_10 (x : U) : (Iff (witnessed x) (∃ u : U, (Mem (flow.record x u (out x)) L)))

-- [GRA-13] 陈旧即版本不等
--   原文：derived(g, v) ⟺ g ≠ v
axiom F_GRA_13 (g v : U) : (Iff (derived g v) (Ne g v))

-- [GRA-14] 提交须带签核包
--   原文：∀ c . repo.commit(c) → signoff.signed(signoff.packet(c))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_GRA_14 : (∀ c : U, ((repo.commit c) → (signoff.signed (signoff.packet c))))

-- [AUD-11] 检查目录闭集
--   原文：ran_checks(sc) ⊆ catalog(sc) ∧ catalog(sc) ⊆ ran_checks(sc)
axiom F_AUD_11 (sc : U) : (And (Subset (ran_checks sc) (catalog sc)) (Subset (catalog sc) (ran_checks sc)))
