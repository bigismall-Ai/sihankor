/-
  自动生成：py/lean_sketch.py（勿手改）｜书：evolution-control｜公式 8 条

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

  本册改写/降级 8 处（逐条注释在公理上方）：
    · EVC-01：算子 `-` 在论域上不可见，译作桩 `uSub`（只保元数）
    · EVC-01：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
    · EVC-02：算子 `-` 在论域上不可见，译作桩 `uSub`（只保元数）
    · EVC-02：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · EVC-07：数字字面量经 `uNum` 进论域（U 里没有原生数）
    · EVC-07：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · EVC-08：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · EVC-08：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom uNum : Nat → U
axiom Pair : U → U → U
axiom uSub : U → U → U
axiom uLe : U → U → Prop
axiom uGe : U → U → Prop
axiom uGt : U → U → Prop

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom abs : U → U
axiom act : U → Prop
axiom baseline : U → U
axiom coalesce : U → Prop
axiom compare : U → U → U
axiom conflict : U → Prop
axiom deadline : U → U
axiom deliver : U → Prop
axiom dispatch : U → Prop
axiom due : U → U → Prop
axiom emit_event : U → Prop
axiom fingerprint : U → U
axiom frozen_fingerprint : U → U
axiom hash : U → U
axiom human_signed : U → Prop
axiom idem : U → U
axiom key : U → U
axiom law_source : U → U
axiom lesion : U → U → Prop
axiom u_measure : U → U  -- 原 measure
axiom new_fact : U → U → Prop
axiom now : U → U
axiom replay : U → Prop
axiom reversible : U → Prop
axiom scope : U → U
axiom settled : U → Prop
axiom size : U → U
axiom start_run : U → Prop
axiom timer_fire : U → Prop
axiom verdict_of : U → U
axiom wake : U → U
axiom watch_fire : U → U → Prop
axiom zero_action : Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [EVC-01] 误差律
--   原文：lesion(m, t) ⟺ abs(measure(t) - baseline(m)) > δ
--   注：`measure` 是 Lean 先占名，译作 `u_measure`
--   注：算子 `-` 在论域上不可见，译作桩 `uSub`（只保元数）
--   注：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
axiom F_EVC_01 (m t δ : U) : (Iff (lesion m t) (uGt (abs (uSub (u_measure t) (baseline m))) δ))

-- [EVC-02] 死区律
--   原文：abs(measure(t) - baseline(m)) ≤ δ → zero_action
--   注：`measure` 是 Lean 先占名，译作 `u_measure`
--   注：算子 `-` 在论域上不可见，译作桩 `uSub`（只保元数）
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_EVC_02 (t m δ : U) : ((uLe (abs (uSub (u_measure t) (baseline m))) δ) → zero_action)

-- [EVC-03] 执行律
--   原文：act(a) ⟺ (∃ m . ∃ t . lesion(m, t)) ∧ a ∈ capacity ∧ (reversible(a) ∨ a ∈ pre_approval_ports)
axiom F_EVC_03 (a capacity pre_approval_ports : U) : (Iff (act a) (And (And (∃ m : U, (∃ t : U, (lesion m t))) (Mem a capacity)) (Or (reversible a) (Mem a pre_approval_ports))))

-- [EVC-04] 回测律
--   原文：verdict_of(v) = compare(post, frozen_expectation)
axiom F_EVC_04 (v post frozen_expectation : U) : (Eq (verdict_of v) (compare post frozen_expectation))

-- [EVC-05] 基线锚律
--   原文：baseline(m) = fingerprint(law_source(m)) ∧ (fingerprint(law_source(m)) ≠ frozen_fingerprint(m) → human_signed(m))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_EVC_05 (m : U) : (And (Eq (baseline m) (fingerprint (law_source m))) ((Ne (fingerprint (law_source m)) (frozen_fingerprint m)) → (human_signed m)))

-- [EVC-06] 定时律
--   原文：timer_fire(t) → emit_event(t) ∧ ¬ start_run(t)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_EVC_06 (t : U) : ((timer_fire t) → (And (emit_event t) (Not (start_run t))))

-- [EVC-07] 到达律
--   原文：(watch_fire(a, t) → (new_fact(a, t) ∧ emit_event(a) ∧ ¬ start_run(a))) ∧ (coalesce(B) ⟺ (size(B) ≥ 1 ∧ wake(B) = 1))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
--   注：数字字面量经 `uNum` 进论域（U 里没有原生数）
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
axiom F_EVC_07 (a t B : U) : (And ((watch_fire a t) → (And (And (new_fact a t) (emit_event a)) (Not (start_run a)))) (Iff (coalesce B) (And (uGe (size B) (uNum 1)) (Eq (wake B) (uNum 1)))))

-- [EVC-08] 到期律
--   原文：(due(x, t) ⟺ now(t) ≥ deadline(x)) ∧ (due(x, t) → (emit_event(x) ∧ ¬ start_run(x))) ∧ (deliver(a) ⟺ (idem(a) = (scope(a), key(a), hash(a)) ∧ (settled(a) → (replay(a) ∨ conflict(a))) ∧ (¬ settled(a) → dispatch(a))))
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
axiom F_EVC_08 (x t a : U) : (And (And (Iff (due x t) (uGe (now t) (deadline x))) ((due x t) → (And (emit_event x) (Not (start_run x))))) (Iff (deliver a) (And (And (Eq (idem a) (Pair (scope a) (Pair (key a) (hash a)))) ((settled a) → (Or (replay a) (conflict a)))) ((Not (settled a)) → (dispatch a)))))
