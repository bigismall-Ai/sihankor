/-
  自动生成：py/lean_sketch.py（勿手改）｜书：intent｜公式 27 条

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

  本册改写/降级 32 处（逐条注释在公理上方）：
    · INT-01：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · INT-02：数字字面量经 `uNum` 进论域（U 里没有原生数）
    · INT-03：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · INT-04：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
    · INT-05：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
    · INT-09：量词 `Σ s2 ∈ …` 的论域约束略去（论域统一 U）
    · INT-09：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
    · INT-09：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
    · INT-09：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
    · INT-10：量词 `Σ i2 ∈ …` 的论域约束略去（论域统一 U）
    · INT-10：量词 `Σ s2 ∈ …` 的论域约束略去（论域统一 U）
    · INT-10：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
    · INT-10：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
    · INT-10：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
    · INT-11：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
    · INT-11：算子 `/` 在论域上不可见，译作桩 `uDiv`（只保元数）
    · INT-12：量词 `Σ s2 ∈ …` 的论域约束略去（论域统一 U）
    · INT-12：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
    · INT-12：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
    · INT-12：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
    · INT-13：数字字面量经 `uNum` 进论域（U 里没有原生数）
    · INT-13：算子 `-` 在论域上不可见，译作桩 `uSub`（只保元数）
    · INT-13：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
    · INT-13：算子 `+` 在论域上不可见，译作桩 `uAdd`（只保元数）
    · INT-16：量词 `Σ i2 ∈ …` 的论域约束略去（论域统一 U）
    · INT-16：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
    · INT-16：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
    · INT-17：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
    · INT-17：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · INT-21：数字字面量经 `uNum` 进论域（U 里没有原生数）
    · INT-21：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · INT-22：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom uNum : Nat → U
axiom boolOf : Prop → U
axiom uBool : U → Prop
axiom uAdd : U → U → U
axiom uSub : U → U → U
axiom uMul : U → U → U
axiom uDiv : U → U → U
axiom uLe : U → U → Prop
axiom uGe : U → U → Prop
axiom uGt : U → U → Prop

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom L : U
axiom count : U → U
axiom intent.C : U
axiom intent.N_max : U
axiom intent.P_emit : U → U → U → U
axiom intent.P_emit_bot : U → U
axiom intent.P_post : U → U → U → U
axiom intent.P_pred : U → U → U → U
axiom intent.P_s : U → U → U
axiom intent.P_upd : U → U → U → U
axiom intent.T : U → U → U → U → U
axiom intent.Z : U → U
axiom intent.ask : U → Prop
axiom intent.backtrack : U → Prop
axiom intent.compiled : U → Prop
axiom intent.cost : U → U
axiom intent.cov : U → U → U
axiom intent.cum_mis : U → U → U
axiom intent.dbot : U → U
axiom intent.eig : U → U
axiom intent.entropy : U → U
axiom intent.envelope : U → U
axiom intent.eps : U
axiom intent.equiv : U → U → Prop
axiom intent.ev_mis : U → U → U → U
axiom intent.ev_ret : U → U
axiom intent.flag : U → Prop
axiom intent.hist.project : U → U → U
axiom intent.hyp.backtrack : U → Prop
axiom intent.hyp.kappa : U → U
axiom intent.hyp.kappa.rec : U → U → U → U
axiom intent.hyp.open.rec : U → U → U → U
axiom intent.hyp.replay.kappa : U → U → U
axiom intent.hyp.replay.state : U → U → U
axiom intent.hyp.state : U → U
axiom intent.hyp.trans.rec : U → U → U → U
axiom intent.hypothesis.kappa_changed : U → Prop
axiom intent.hypothesis.opened : U → Prop
axiom intent.hypothesis.transitioned : U → Prop
axiom intent.ind : U → U → U
axiom intent.judge.admit : U → U → U → U → Prop
axiom intent.judge.source : U → U
axiom intent.judge.verdict : U → U → U → U
axiom intent.jump : U → U → U → U
axiom intent.kappa : U
axiom intent.log_odds : U → U → U → U
axiom intent.logr : U → U → U
axiom intent.pi0 : U → U
axiom intent.smax : U → U
axiom intent.state : U → U
axiom intent.subsumes : U → U → Prop
axiom intent.theta : U → U
axiom intent.trace : U → U → U
axiom intent.tree.child : U → U → Prop
axiom intent.tree.restatement : U → U → Prop
axiom intent.workorder.link_hash : U → U
axiom workorder.sealed_hash : U → U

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

-- [INT-09] 预测行
--   原文：intent.P_pred(t, i, s) = (Σ s2 ∈ S . intent.T(s, s2, o, i) * intent.P_post(tp, i, s2))
--   注：量词 `Σ s2 ∈ …` 的论域约束略去（论域统一 U）
--   注：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
--   注：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
--   注：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
axiom F_INT_09 (t i s o tp : U) : (Eq (intent.P_pred t i s) (boolOf (∃ s2 : U, (uBool (uMul (intent.T s s2 o i) (intent.P_post tp i s2))))))

-- [INT-10] 归一分母
--   原文：intent.Z(t) = (Σ i2 ∈ I . Σ s2 ∈ S . intent.P_emit(o, i2, s2) * intent.P_pred(t, i2, s2))
--   注：量词 `Σ i2 ∈ …` 的论域约束略去（论域统一 U）
--   注：量词 `Σ s2 ∈ …` 的论域约束略去（论域统一 U）
--   注：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
--   注：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
--   注：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
axiom F_INT_10 (t o : U) : (Eq (intent.Z t) (boolOf (∃ i2 : U, (∃ s2 : U, (uBool (uMul (intent.P_emit o i2 s2) (intent.P_pred t i2 s2)))))))

-- [INT-11] 更新行
--   原文：intent.P_upd(t, i, s) = (intent.P_emit(o, i, s) * intent.P_pred(t, i, s)) / intent.Z(t)
--   注：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
--   注：算子 `/` 在论域上不可见，译作桩 `uDiv`（只保元数）
axiom F_INT_11 (t i s o : U) : (Eq (intent.P_upd t i s) (uDiv (uMul (intent.P_emit o i s) (intent.P_pred t i s)) (intent.Z t)))

-- [INT-12] 跳变行
--   原文：intent.P_post(t, i, s) = (Σ s2 ∈ S . intent.ind(intent.jump(s2, o, i), s) * intent.P_upd(t, i, s2))
--   注：量词 `Σ s2 ∈ …` 的论域约束略去（论域统一 U）
--   注：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
--   注：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
--   注：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
axiom F_INT_12 (t i s o : U) : (Eq (intent.P_post t i s) (boolOf (∃ s2 : U, (uBool (uMul (intent.ind (intent.jump s2 o i) s) (intent.P_upd t i s2))))))

-- [INT-13] 先验混地板
--   原文：intent.pi0(i) = (1 - eps0) * intent.smax(i) + eps0 * intent.dbot(i)
--   注：数字字面量经 `uNum` 进论域（U 里没有原生数）
--   注：算子 `-` 在论域上不可见，译作桩 `uSub`（只保元数）
--   注：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
--   注：算子 `+` 在论域上不可见，译作桩 `uAdd`（只保元数）
axiom F_INT_13 (i eps0 : U) : (Eq (intent.pi0 i) (uAdd (uMul (uSub (uNum 1) eps0) (intent.smax i)) (uMul eps0 (intent.dbot i))))

-- [INT-14] 失配尺
--   原文：intent.ev_mis(o, i, s) = intent.logr(intent.P_emit(o, i, s), intent.P_emit_bot(o))
axiom F_INT_14 (o i s : U) : (Eq (intent.ev_mis o i s) (intent.logr (intent.P_emit o i s) (intent.P_emit_bot o)))

-- [INT-16] 边缘态
--   原文：intent.P_s(t, s) = (Σ i2 ∈ I . intent.P_post(t, i2, s))
--   注：量词 `Σ i2 ∈ …` 的论域约束略去（论域统一 U）
--   注：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
--   注：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
axiom F_INT_16 (t s : U) : (Eq (intent.P_s t s) (boolOf (∃ i2 : U, (uBool (intent.P_post t i2 s)))))

-- [INT-15] 回退尺
--   原文：intent.log_odds(t, s2, s) = intent.logr(intent.P_s(t, s2), intent.P_s(t, s))
axiom F_INT_15 (t s2 s : U) : (Eq (intent.log_odds t s2 s) (intent.logr (intent.P_s t s2) (intent.P_s t s)))

-- [INT-17] P9有限形
--   原文：intent.cum_mis(n, i) ≥ delta * n
--   注：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
axiom F_INT_17 (n i delta : U) : (uGe (intent.cum_mis n i) (uMul delta n))

-- [INT-18] 包线收纳
--   原文：intent.subsumes(i1, i2) ⟺ intent.envelope(i1) ⊆ intent.envelope(i2)
axiom F_INT_18 (i1 i2 : U) : (Iff (intent.subsumes i1 i2) (Subset (intent.envelope i1) (intent.envelope i2)))

-- [INT-19] 判同含双向收纳
--   原文：intent.equiv(i1, i2) → intent.subsumes(i1, i2) ∧ intent.subsumes(i2, i1)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_INT_19 (i1 i2 : U) : ((intent.equiv i1 i2) → (And (intent.subsumes i1 i2) (intent.subsumes i2 i1)))

-- [INT-20] 塌缩闸
--   原文：intent.subsumes(i1, i2) ∧ ¬intent.subsumes(i2, i1) → ¬intent.equiv(i1, i2)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_INT_20 (i1 i2 : U) : ((And (intent.subsumes i1 i2) (Not (intent.subsumes i2 i1))) → (Not (intent.equiv i1 i2)))

-- [INT-21] 假设承诺域
--   原文：0 ≤ intent.hyp.kappa(h) ∧ intent.hyp.kappa(h) ≤ 1
--   注：数字字面量经 `uNum` 进论域（U 里没有原生数）
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_INT_21 (h : U) : (And (uLe (uNum 0) (intent.hyp.kappa h)) (uLe (intent.hyp.kappa h) (uNum 1)))

-- [INT-22] 假设回退随己闸
--   原文：intent.hyp.backtrack(h) → intent.ev_ret(intent.hyp.state(h)) ≥ intent.theta(intent.hyp.kappa(h))
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_INT_22 (h : U) : ((intent.hyp.backtrack h) → (uGe (intent.ev_ret (intent.hyp.state h)) (intent.theta (intent.hyp.kappa h))))

-- [INT-23] 立假设入账
--   原文：intent.hypothesis.opened(h) → intent.hyp.open.rec(h, intent.hyp.kappa(h), intent.hyp.state(h)) ∈ L
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_INT_23 (h : U) : ((intent.hypothesis.opened h) → (Mem (intent.hyp.open.rec h (intent.hyp.kappa h) (intent.hyp.state h)) L))

-- [INT-24] 改κ入账
--   原文：intent.hypothesis.kappa_changed(h) → intent.hyp.kappa.rec(h, intent.hyp.kappa(h), intent.hyp.state(h)) ∈ L
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_INT_24 (h : U) : ((intent.hypothesis.kappa_changed h) → (Mem (intent.hyp.kappa.rec h (intent.hyp.kappa h) (intent.hyp.state h)) L))

-- [INT-25] 状态迁移入账
--   原文：intent.hypothesis.transitioned(h) → intent.hyp.trans.rec(h, intent.hyp.kappa(h), intent.hyp.state(h)) ∈ L
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_INT_25 (h : U) : ((intent.hypothesis.transitioned h) → (Mem (intent.hyp.trans.rec h (intent.hyp.kappa h) (intent.hyp.state h)) L))

-- [INT-26] 假设账重放
--   原文：intent.hyp.kappa(h) = intent.hyp.replay.kappa(L, h) ∧ intent.hyp.state(h) = intent.hyp.replay.state(L, h)
axiom F_INT_26 (h : U) : (And (Eq (intent.hyp.kappa h) (intent.hyp.replay.kappa L h)) (Eq (intent.hyp.state h) (intent.hyp.replay.state L h)))

-- [INT-27] 意图树与工单同会话绑定
--   原文：intent.compiled(e) → intent.workorder.link_hash(e) = workorder.sealed_hash(e)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_INT_27 (e : U) : ((intent.compiled e) → (Eq (intent.workorder.link_hash e) (workorder.sealed_hash e)))
