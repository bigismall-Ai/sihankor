/-
  自动生成：py/lean_sketch.py（勿手改）｜书：memory｜公式 15 条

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
axiom J : SContent → SContent → Rat
axiom V : SContent → Nat → Rat
axiom V0 : SContent → Rat
axiom absent_after : SContent → Prop
axiom age : SContent → Nat → Nat
axiom argmin_value : List SClaim → SId
axiom artifact_written : SContent → Prop
axiom audit : SId
axiom calibration : SId
axiom candidates : SId → List SClaim
axiom u_control : SId  -- 原 control
axiom count : List SClaim → Nat
axiom decay : Rat → Nat → Nat → Rat
axiom decays : SContent → Prop
axiom declared : List SContent → Prop
axiom declared_scope : SContent → Prop
axiom delete : SContent → Prop
axiom delivered : SId → List SClaim
axiom dual_seat : SContent → SContent → Prop
axiom form_of : SContent → SContent
axiom forms : List SContent
axiom higher_value : SContent → SContent → SId
axiom inject : SContent → Prop
axiom len_each : List SClaim → Nat
axiom lesson : SContent → Prop
axiom max_len : Nat
axiom memory.active : SState
axiom memory.quarantined : SState
axiom merge_into : SContent → SContent → Prop
axiom named : SContent → Prop
axiom no_lesson : SContent → Prop
axiom not_evictable : SContent → Prop
axiom permanent : SContent → Prop
axiom present_before : SContent → Prop
axiom promote : SContent → Prop
axiom promoter : SContent → SContent
axiom proposal : SContent → Prop
axiom proposal_signed : SContent → Prop
axiom provenance : SContent → List SClaim
axiom rank : SId → SContent → List SClaim
axiom req_count : SId → Nat
axiom same : SContent → SContent → Prop
axiom scope_of : SContent → SId
axiom scopes : List SId
axiom share : List SClaim → Rat
axiom shrink_logged : SId → Prop
axiom status : SContent → SState
axiom status_before : SContent → SState
axiom threshold_ok : SContent → SContent → Rat → Rat → Prop
axiom top : List SClaim → Nat → List SClaim
axiom trusted : SContent → Prop
axiom usage : SContent → SId
axiom value_const : SContent → Prop
axiom write : SContent → Prop
axiom writer : SContent → SContent

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [MEM-01] 校准衰减
--   原文：V(m,t) = decay(V0(m), age(m,t), tau)
axiom F_MEM_01 (m : SContent) (t tau : Nat) : (Eq (V m t) (decay (V0 m) (age m t) tau))

-- [MEM-02] 容量淘汰
--   原文：count(calibration_set) ≤ K ∧ eviction_order = argmin_value(calibration_set)
axiom F_MEM_02 (calibration_set : List SClaim) (K : Nat) (eviction_order : SId) : (And ((count calibration_set) ≤ K) (Eq eviction_order (argmin_value calibration_set)))

-- [MEM-03] 相似去重
--   原文：J(m,m2) ≥ theta_dup → merge_into(m,m2) ∧ kept = higher_value(m,m2)
axiom F_MEM_03 (m m2 : SContent) (theta_dup : Rat) (kept : SId) : (((J m m2) ≥ theta_dup) → (And (merge_into m m2) (Eq kept (higher_value m m2))))

-- [MEM-04] 注入配额
--   原文：injected = top(rank(q,m), N) ∧ len_each(injected) ≤ max_len ∧ share(injected) ≤ s
axiom F_MEM_04 (injected : List SClaim) (q : SId) (m : SContent) (N : Nat) (s : Rat) : (And (And (Eq injected (top (rank q m) N)) ((len_each injected) ≤ max_len)) ((share injected) ≤ s))

-- [MEM-05] 用途分层
--   原文：(usage(m) = audit ∨ usage(m) = control) → permanent(m) ∧ value_const(m) ∧ not_evictable(m) ∧ (usage(m) = calibration → decays(m))
axiom F_MEM_05 (m : SContent) : ((Or (Eq (usage m) audit) (Eq (usage m) u_control)) → (And (And (And (permanent m) (value_const m)) (not_evictable m)) ((Eq (usage m) calibration) → (decays m))))

-- [MEM-06] 判同双席
--   原文：same(m,m2) → dual_seat(m,m2) ∧ threshold_ok(m,m2,t_hi,t_lo)
axiom F_MEM_06 (m m2 : SContent) (t_hi t_lo : Rat) : ((same m m2) → (And (dual_seat m m2) (threshold_ok m m2 t_hi t_lo)))

-- [MEM-07] 点名删除
--   原文：(delete(x) → named(x)) ∧ ((present_before(x) ∧ absent_after(x)) → named(x)) ∧ (not_evictable(x) → ¬delete(x))
axiom F_MEM_07 (x : SContent) : (And (And ((delete x) → (named x)) ((And (present_before x) (absent_after x)) → (named x))) ((not_evictable x) → (Not (delete x))))

-- [MEM-08] 召回过取
--   原文：count(candidates(q)) ≤ cap ∧ (count(candidates(q)) ≥ req_count(q) * multiplier ∨ cap < req_count(q) * multiplier) ∧ (count(delivered(q)) ≥ req_count(q) ∨ shrink_logged(q))
axiom F_MEM_08 (q : SId) (cap multiplier : Nat) : (And (And ((count (candidates q)) ≤ cap) (Or ((count (candidates q)) ≥ ((req_count q) * multiplier)) (cap < ((req_count q) * multiplier)))) (Or ((count (delivered q)) ≥ (req_count q)) (shrink_logged q)))

-- [MEM-09] 沉淀必提案
--   原文：lesson(s) → (proposal(s) ∧ (artifact_written(s) → proposal_signed(s)))
axiom F_MEM_09 (s : SContent) : ((lesson s) → (And (proposal s) ((artifact_written s) → (proposal_signed s))))

-- [MEM-10] 知识形态闭集
--   原文：lesson(s) → (form_of(s) ∈ forms ∧ declared(forms))
axiom F_MEM_10 (s : SContent) : ((lesson s) → (And ((form_of s) ∈ forms) (declared forms)))

-- [MEM-11] 无则不产
--   原文：no_lesson(s) → ¬proposal(s)
axiom F_MEM_11 (s : SContent) : ((no_lesson s) → (Not (proposal s)))

-- [MEM-12] 落位声明
--   原文：artifact_written(s) → (declared_scope(s) ∧ scope_of(s) ∈ scopes)
axiom F_MEM_12 (s : SContent) : ((artifact_written s) → (And (declared_scope s) ((scope_of s) ∈ scopes)))

-- [MEM-13] 写入隔离
--   原文：write(m) → (trusted(writer(m)) ∨ status(m) = memory.quarantined)
axiom F_MEM_13 (m : SContent) : ((write m) → (Or (trusted (writer m)) (Eq (status m) memory.quarantined)))

-- [MEM-14] 可信转正
--   原文：promote(m) → (status_before(m) = memory.quarantined ∧ count(provenance(m)) > 0 ∧ trusted(promoter(m)))
axiom F_MEM_14 (m : SContent) : ((promote m) → (And (And (Eq (status_before m) memory.quarantined) ((count (provenance m)) > 0)) (trusted (promoter m))))

-- [MEM-15] 注入只认活跃态
--   原文：inject(m) → status(m) = memory.active
axiom F_MEM_15 (m : SContent) : ((inject m) → (Eq (status m) memory.active))
