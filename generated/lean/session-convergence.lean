/-
  自动生成：py/lean_sketch.py（勿手改）｜书：session-convergence｜公式 7 条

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
    · CONV-03：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · CONV-07：数字字面量经 `uNum` 进论域（U 里没有原生数）
    · CONV-07：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · CONV-07：算子 `<` 在论域上不可见，译作桩 `uLt`（只保元数）
    · CONV-07：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
    · CONV-07：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom uNum : Nat → U
axiom uLe : U → U → Prop
axiom uGe : U → U → Prop
axiom uLt : U → U → Prop
axiom uGt : U → U → Prop

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom F : U → U
axiom R : U → U
axiom Tests : U
axiom W_min : U → U
axiom contracting : U → U → Prop
axiom destructive : U → U → Prop
axiom dist : U → U → U
axiom finite : U → Prop
axiom first_progress_rounds : U → U
axiom fixpoint : U → U
axiom u_iterate : U → U → U → U  -- 原 iterate
axiom p90 : U → U
axiom pass_hist : U → U
axiom pow : U → U
axiom progress : U → U → Prop
axiom quiet : U → U → Prop
axiom quiet_after : U → U → U → Prop
axiom regressed_at : U → U → Prop
axiom stalling : U → U → Prop
axiom wf_subset : U → Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [CONV-01] 良基收敛
--   原文：((finite(Tests) ∧ (∀ s . F(s) ⊆ Tests)) → wf_subset(pow(Tests)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CONV_01 : ((And (finite Tests) (∀ s : U, (Subset (F s) Tests))) → (wf_subset (pow Tests)))

-- [CONV-02] 真进步
--   原文：(progress(s1, s2) ⟺ (F(s2) ⊆ F(s1) ∧ F(s2) ≠ F(s1)))
axiom F_CONV_02 (s1 s2 : U) : (Iff (progress s1 s2) (And (Subset (F s2) (F s1)) (Ne (F s2) (F s1))))

-- [CONV-03] 缠斗判定
--   原文：(stalling(s, w) ⟺ (quiet(s, w) ∧ w ≥ W_min(s)))
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
axiom F_CONV_03 (s w : U) : (Iff (stalling s w) (And (quiet s w) (uGe w (W_min s))))

-- [CONV-04] 回退两型
--   原文：(destructive(s, i) ⟺ (regressed_at(s, i) ∧ quiet_after(s, i, R(s))))
axiom F_CONV_04 (s i : U) : (Iff (destructive s i) (And (regressed_at s i) (quiet_after s i (R s))))

-- [CONV-05] 缠斗窗派生
--   原文：(W_min(q) = p90(first_progress_rounds(pass_hist(q))))
axiom F_CONV_05 (q : U) : (Eq (W_min q) (p90 (first_progress_rounds (pass_hist q))))

-- [CONV-06] 回退窗派生
--   原文：(R(q) = W_min(q))
axiom F_CONV_06 (q : U) : (Eq (R q) (W_min q))

-- [CONV-07] 收敛率
--   原文：(contracting(T, λ) ∧ (0 ≤ λ) ∧ (λ < 1) → (∀ ε . (ε > 0) → ∃ N . ∀ n . (n ≥ N) → dist(iterate(T, n, s), fixpoint(T)) < ε))
--   注：数字字面量经 `uNum` 进论域（U 里没有原生数）
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
--   注：算子 `<` 在论域上不可见，译作桩 `uLt`（只保元数）
--   注：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
--   注：`iterate` 是 Lean 先占名，译作 `u_iterate`
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CONV_07 (T lam s : U) : ((And (And (contracting T lam) (uLe (uNum 0) lam)) (uLt lam (uNum 1))) → (∀ ε : U, ((uGt ε (uNum 0)) → (∃ N : U, (∀ n : U, ((uGe n N) → (uLt (dist (u_iterate T n s) (fixpoint T)) ε)))))))
