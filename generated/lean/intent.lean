/-
  自动生成：py/lean_sketch.py（勿手改）｜书：intent｜公式 8 条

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

  本册改写/降级 5 处（逐条注释在公理上方）：
    · INT-01：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · INT-02：数字字面量经 `uNum` 进论域（U 里没有原生数）
    · INT-03：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · INT-04：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
    · INT-05：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom uNum : Nat → U
axiom uLe : U → U → Prop
axiom uGe : U → U → Prop
axiom uGt : U → U → Prop

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom count : U → U
axiom intent.C : U
axiom intent.N_max : U
axiom intent.ask : U → Prop
axiom intent.backtrack : U → Prop
axiom intent.cost : U → U
axiom intent.cov : U → U → U
axiom intent.eig : U → U
axiom intent.entropy : U → U
axiom intent.eps : U
axiom intent.equiv : U → U → Prop
axiom intent.ev_ret : U → U
axiom intent.flag : U → Prop
axiom intent.hist.project : U → U → U
axiom intent.judge.admit : U → U → U → U → Prop
axiom intent.judge.source : U → U
axiom intent.judge.verdict : U → U → U → U
axiom intent.kappa : U
axiom intent.state : U → U
axiom intent.theta : U → U
axiom intent.trace : U → U → U
axiom intent.tree.child : U → U → Prop
axiom intent.tree.restatement : U → U → Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [INT-01] 历史投射上界
--   原文：count(intent.hist.project(h, task)) ≤ intent.N_max
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_INT_01 (h task : U) : (uLe (count (intent.hist.project h task)) intent.N_max)

-- [INT-02] 覆盖缺失不确认
--   原文：intent.cov(K, d) = 0 → intent.state(x) ≠ intent.C
--   注：数字字面量经 `uNum` 进论域（U 里没有原生数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_INT_02 (K d x : U) : ((Eq (intent.cov K d) (uNum 0)) → (Ne (intent.state x) intent.C))

-- [INT-03] 回退闸
--   原文：intent.backtrack(s) → intent.ev_ret(s) ≥ intent.theta(intent.kappa)
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_INT_03 (s : U) : ((intent.backtrack s) → (uGe (intent.ev_ret s) (intent.theta intent.kappa)))

-- [INT-04] 问策划算
--   原文：intent.ask(q) ⟺ intent.eig(q) > intent.cost(q)
--   注：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
axiom F_INT_04 (q : U) : (Iff (intent.ask q) (uGt (intent.eig q) (intent.cost q)))

-- [INT-05] 弥散标记
--   原文：intent.entropy(o) > intent.eps → intent.flag(unknown)
--   注：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_INT_05 (o unknown : U) : ((uGt (intent.entropy o) intent.eps) → (intent.flag unknown))

-- [INT-06] 轨迹等价
--   原文：intent.equiv(i1, i2) ⟺ ∀ pi . intent.trace(pi, i1) = intent.trace(pi, i2)
axiom F_INT_06 (i1 i2 : U) : (Iff (intent.equiv i1 i2) (∀ pi : U, (Eq (intent.trace pi i1) (intent.trace pi i2))))

-- [INT-07] 判同双席位独立
--   原文：intent.judge.admit(seat1, seat2, a, b) → intent.judge.source(seat1) ≠ intent.judge.source(seat2) ∧ intent.judge.verdict(seat1, a, b) = intent.judge.verdict(seat2, a, b)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_INT_07 (seat1 seat2 a b : U) : ((intent.judge.admit seat1 seat2 a b) → (And (Ne (intent.judge.source seat1) (intent.judge.source seat2)) (Eq (intent.judge.verdict seat1 a b) (intent.judge.verdict seat2 a b))))

-- [INT-08] 树良构不复述
--   原文：intent.tree.child(p, c) → ¬intent.tree.restatement(p, c)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_INT_08 (p c : U) : ((intent.tree.child p c) → (Not (intent.tree.restatement p c)))
