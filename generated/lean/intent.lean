/-
  自动生成：py/lean_sketch.py（勿手改）｜书：intent｜公式 27 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SClaim SContent SId SState STrace SVerdict : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom STrace : Type
axiom SVerdict : Type

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom I : List SId
axiom L : List SContent
axiom count : List SClaim → Nat
axiom intent.C : SState
axiom intent.N_max : Nat
axiom intent.P_emit : SContent → SId → SState → Rat
axiom intent.P_emit_bot : SContent → Rat
axiom intent.P_post : Nat → SId → SState → Rat
axiom intent.P_pred : Nat → SId → SState → Rat
axiom intent.P_s : Nat → SState → Rat
axiom intent.P_upd : Nat → SId → SState → Rat
axiom intent.T : SState → SState → SContent → SId → Rat
axiom intent.Z : Nat → Rat
axiom intent.ask : SId → Prop
axiom intent.backtrack : SState → Prop
axiom intent.compiled : SId → Prop
axiom intent.cost : SId → Rat
axiom intent.cov : List SId → SId → Nat
axiom intent.cum_mis : Rat → SId → Rat
axiom intent.dbot : SId → Rat
axiom intent.eig : SId → Rat
axiom intent.entropy : SContent → Rat
axiom intent.envelope : SId → List SClaim
axiom intent.eps : Rat
axiom intent.equiv : SId → SId → Prop
axiom intent.ev_mis : SContent → SId → SState → Rat
axiom intent.ev_ret : SState → Rat
axiom intent.flag : SVerdict → Prop
axiom intent.hist.project : STrace → SId → List SClaim
axiom intent.hyp.backtrack : SId → Prop
axiom intent.hyp.kappa : SId → Rat
axiom intent.hyp.kappa.rec : SId → Rat → SState → SContent
axiom intent.hyp.open.rec : SId → Rat → SState → SContent
axiom intent.hyp.replay.kappa : List SContent → SId → Rat
axiom intent.hyp.replay.state : List SContent → SId → SState
axiom intent.hyp.state : SId → SState
axiom intent.hyp.trans.rec : SId → Rat → SState → SContent
axiom intent.hypothesis.kappa_changed : SId → Prop
axiom intent.hypothesis.opened : SId → Prop
axiom intent.hypothesis.transitioned : SId → Prop
axiom intent.ind : SState → SState → Rat
axiom intent.judge.admit : SId → SId → SClaim → SClaim → Prop
axiom intent.judge.source : SId → SId
axiom intent.judge.verdict : SId → SClaim → SClaim → SVerdict
axiom intent.jump : SState → SContent → SId → SState
axiom intent.kappa : Rat
axiom intent.log_odds : Nat → SState → SState → Rat
axiom intent.logr : Rat → Rat → Rat
axiom intent.pi0 : SId → Rat
axiom intent.smax : SId → Rat
axiom intent.state : SId → SState
axiom intent.subsumes : SId → SId → Prop
axiom intent.theta : Rat → Rat
axiom intent.trace : SId → SId → STrace
axiom intent.tree.child : SClaim → SClaim → Prop
axiom intent.tree.restatement : SClaim → SClaim → Prop
axiom intent.workorder.link_hash : SId → SContent
axiom unknown : SVerdict
axiom workorder.sealed_hash : SId → SContent

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [INT-01] 历史投射上界
--   原文：count(intent.hist.project(h, task)) ≤ intent.N_max
axiom F_INT_01 (h : STrace) (task : SId) : ((count (intent.hist.project h task)) ≤ intent.N_max)

-- [INT-02] 覆盖缺失不确认
--   原文：intent.cov(K, d) = 0 → intent.state(x) ≠ intent.C
axiom F_INT_02 (K : List SId) (d x : SId) : ((Eq (intent.cov K d) 0) → (Ne (intent.state x) intent.C))

-- [INT-03] 回退闸
--   原文：intent.backtrack(s) → intent.ev_ret(s) ≥ intent.theta(intent.kappa)
axiom F_INT_03 (s : SState) : ((intent.backtrack s) → ((intent.ev_ret s) ≥ (intent.theta intent.kappa)))

-- [INT-04] 问策划算
--   原文：intent.ask(q) ⟺ intent.eig(q) > intent.cost(q)
axiom F_INT_04 (q : SId) : (Iff (intent.ask q) ((intent.eig q) > (intent.cost q)))

-- [INT-05] 弥散标记
--   原文：intent.entropy(o) > intent.eps → intent.flag(unknown)
axiom F_INT_05 (o : SContent) : (((intent.entropy o) > intent.eps) → (intent.flag unknown))

-- [INT-06] 轨迹等价
--   原文：intent.equiv(i1, i2) ⟺ ∀ pi . intent.trace(pi, i1) = intent.trace(pi, i2)
axiom F_INT_06 (i1 i2 : SId) : (Iff (intent.equiv i1 i2) (∀ pi : SId, (Eq (intent.trace pi i1) (intent.trace pi i2))))

-- [INT-07] 判同双席位独立
--   原文：intent.judge.admit(seat1, seat2, a, b) → intent.judge.source(seat1) ≠ intent.judge.source(seat2) ∧ intent.judge.verdict(seat1, a, b) = intent.judge.verdict(seat2, a, b)
axiom F_INT_07 (seat1 seat2 : SId) (a b : SClaim) : ((intent.judge.admit seat1 seat2 a b) → (And (Ne (intent.judge.source seat1) (intent.judge.source seat2)) (Eq (intent.judge.verdict seat1 a b) (intent.judge.verdict seat2 a b))))

-- [INT-08] 树良构不复述
--   原文：intent.tree.child(p, c) → ¬intent.tree.restatement(p, c)
axiom F_INT_08 (p c : SClaim) : ((intent.tree.child p c) → (Not (intent.tree.restatement p c)))

-- [INT-09] 预测行
--   原文：intent.P_pred(t, i, s) = (Σ s2 ∈ S . intent.T(s, s2, o, i) * intent.P_post(tp, i, s2))
axiom F_INT_09 (t : Nat) (i : SId) (s : SState) (S : List SState) (o : SContent) (tp : Nat) : (Eq (intent.P_pred t i s) (List.foldr (fun s2 acc1 => ((intent.T s s2 o i) * (intent.P_post tp i s2)) + acc1) 0 S))

-- [INT-10] 归一分母
--   原文：intent.Z(t) = (Σ i2 ∈ I . Σ s2 ∈ S . intent.P_emit(o, i2, s2) * intent.P_pred(t, i2, s2))
axiom F_INT_10 (t : Nat) (S : List SState) (o : SContent) : (Eq (intent.Z t) (List.foldr (fun i2 acc2 => (List.foldr (fun s2 acc1 => ((intent.P_emit o i2 s2) * (intent.P_pred t i2 s2)) + acc1) 0 S) + acc2) 0 I))

-- [INT-11] 更新行
--   原文：intent.P_upd(t, i, s) = (intent.P_emit(o, i, s) * intent.P_pred(t, i, s)) / intent.Z(t)
axiom F_INT_11 (t : Nat) (i : SId) (s : SState) (o : SContent) : (Eq (intent.P_upd t i s) (((intent.P_emit o i s) * (intent.P_pred t i s)) / (intent.Z t)))

-- [INT-12] 跳变行
--   原文：intent.P_post(t, i, s) = (Σ s2 ∈ S . intent.ind(intent.jump(s2, o, i), s) * intent.P_upd(t, i, s2))
axiom F_INT_12 (t : Nat) (i : SId) (s : SState) (S : List SState) (o : SContent) : (Eq (intent.P_post t i s) (List.foldr (fun s2 acc1 => ((intent.ind (intent.jump s2 o i) s) * (intent.P_upd t i s2)) + acc1) 0 S))

-- [INT-13] 先验混地板
--   原文：intent.pi0(i) = (1 - eps0) * intent.smax(i) + eps0 * intent.dbot(i)
axiom F_INT_13 (i : SId) (eps0 : Rat) : (Eq (intent.pi0 i) (((1 - eps0) * (intent.smax i)) + (eps0 * (intent.dbot i))))

-- [INT-14] 失配尺
--   原文：intent.ev_mis(o, i, s) = intent.logr(intent.P_emit(o, i, s), intent.P_emit_bot(o))
axiom F_INT_14 (o : SContent) (i : SId) (s : SState) : (Eq (intent.ev_mis o i s) (intent.logr (intent.P_emit o i s) (intent.P_emit_bot o)))

-- [INT-16] 边缘态
--   原文：intent.P_s(t, s) = (Σ i2 ∈ I . intent.P_post(t, i2, s))
axiom F_INT_16 (t : Nat) (s : SState) : (Eq (intent.P_s t s) (List.foldr (fun i2 acc1 => (intent.P_post t i2 s) + acc1) 0 I))

-- [INT-15] 回退尺
--   原文：intent.log_odds(t, s2, s) = intent.logr(intent.P_s(t, s2), intent.P_s(t, s))
axiom F_INT_15 (t : Nat) (s2 s : SState) : (Eq (intent.log_odds t s2 s) (intent.logr (intent.P_s t s2) (intent.P_s t s)))

-- [INT-17] P9有限形
--   原文：intent.cum_mis(n, i) ≥ delta * n
axiom F_INT_17 (n : Rat) (i : SId) (delta : Rat) : ((intent.cum_mis n i) ≥ (delta * n))

-- [INT-18] 包线收纳
--   原文：intent.subsumes(i1, i2) ⟺ intent.envelope(i1) ⊆ intent.envelope(i2)
axiom F_INT_18 (i1 i2 : SId) : (Iff (intent.subsumes i1 i2) (∀ sub1 : SClaim, (sub1 ∈ (intent.envelope i1) → sub1 ∈ (intent.envelope i2))))

-- [INT-19] 判同含双向收纳
--   原文：intent.equiv(i1, i2) → intent.subsumes(i1, i2) ∧ intent.subsumes(i2, i1)
axiom F_INT_19 (i1 i2 : SId) : ((intent.equiv i1 i2) → (And (intent.subsumes i1 i2) (intent.subsumes i2 i1)))

-- [INT-20] 塌缩闸
--   原文：intent.subsumes(i1, i2) ∧ ¬intent.subsumes(i2, i1) → ¬intent.equiv(i1, i2)
axiom F_INT_20 (i1 i2 : SId) : ((And (intent.subsumes i1 i2) (Not (intent.subsumes i2 i1))) → (Not (intent.equiv i1 i2)))

-- [INT-21] 假设承诺域
--   原文：0 ≤ intent.hyp.kappa(h) ∧ intent.hyp.kappa(h) ≤ 1
axiom F_INT_21 (h : SId) : (And (0 ≤ (intent.hyp.kappa h)) ((intent.hyp.kappa h) ≤ 1))

-- [INT-22] 假设回退随己闸
--   原文：intent.hyp.backtrack(h) → intent.ev_ret(intent.hyp.state(h)) ≥ intent.theta(intent.hyp.kappa(h))
axiom F_INT_22 (h : SId) : ((intent.hyp.backtrack h) → ((intent.ev_ret (intent.hyp.state h)) ≥ (intent.theta (intent.hyp.kappa h))))

-- [INT-23] 立假设入账
--   原文：intent.hypothesis.opened(h) → intent.hyp.open.rec(h, intent.hyp.kappa(h), intent.hyp.state(h)) ∈ L
axiom F_INT_23 (h : SId) : ((intent.hypothesis.opened h) → ((intent.hyp.open.rec h (intent.hyp.kappa h) (intent.hyp.state h)) ∈ L))

-- [INT-24] 改κ入账
--   原文：intent.hypothesis.kappa_changed(h) → intent.hyp.kappa.rec(h, intent.hyp.kappa(h), intent.hyp.state(h)) ∈ L
axiom F_INT_24 (h : SId) : ((intent.hypothesis.kappa_changed h) → ((intent.hyp.kappa.rec h (intent.hyp.kappa h) (intent.hyp.state h)) ∈ L))

-- [INT-25] 状态迁移入账
--   原文：intent.hypothesis.transitioned(h) → intent.hyp.trans.rec(h, intent.hyp.kappa(h), intent.hyp.state(h)) ∈ L
axiom F_INT_25 (h : SId) : ((intent.hypothesis.transitioned h) → ((intent.hyp.trans.rec h (intent.hyp.kappa h) (intent.hyp.state h)) ∈ L))

-- [INT-26] 假设账重放
--   原文：intent.hyp.kappa(h) = intent.hyp.replay.kappa(L, h) ∧ intent.hyp.state(h) = intent.hyp.replay.state(L, h)
axiom F_INT_26 (h : SId) : (And (Eq (intent.hyp.kappa h) (intent.hyp.replay.kappa L h)) (Eq (intent.hyp.state h) (intent.hyp.replay.state L h)))

-- [INT-27] 意图树与工单同会话绑定
--   原文：intent.compiled(e) → intent.workorder.link_hash(e) = workorder.sealed_hash(e)
axiom F_INT_27 (e : SId) : ((intent.compiled e) → (Eq (intent.workorder.link_hash e) (workorder.sealed_hash e)))
