/-
  自动生成：py/lean_sketch.py（勿手改）｜书：seat｜公式 5 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SId : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom SId : Type

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom seat.absent_named : SId → Prop
axiom seat.access_present : SId → Prop
axiom seat.auth_failed : SId → Prop
axiom seat.dispatch_ok : SId → Prop
axiom seat.forbidden_clear : SId → Prop
axiom seat.key_expired : SId
axiom seat.key_invalid : SId
axiom seat.models_typed : SId → Prop
axiom seat.probe_result : SId → SId
axiom seat.protocol_closed : SId → Prop
axiom seat.reason_named : SId → Prop
axiom seat.refs_registered : SId → Prop
axiom seat.rejected : SId → Prop
axiom seat.required_ok : SId → Prop
axiom seat.resolved : SId → Prop
axiom seat.retired_absent : SId → Prop
axiom seat.roles_closed : SId → Prop
axiom seat.seat_count : SId → Nat
axiom seat.segment_ok : SId → Prop
axiom seat.single_table : SId → Prop
axiom seat.source_closed : SId → Prop
axiom seat.table_present : SId → Prop
axiom seat.zero : Nat

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [SEAT-01] 接入段结构律
--   原文：∀ s ∈ seat_Segments . seat.segment_ok(s) ⟺ (seat.protocol_closed(s) ∧ seat.required_ok(s) ∧ seat.forbidden_clear(s) ∧ seat.models_typed(s))
axiom F_SEAT_01 (seat_Segments : List SId) : (∀ s : SId, (s ∈ seat_Segments → (Iff (seat.segment_ok s) (And (And (And (seat.protocol_closed s) (seat.required_ok s)) (seat.forbidden_clear s)) (seat.models_typed s)))))

-- [SEAT-02] 派席表结构律
--   原文：∀ d ∈ seat_Dispatches . seat.dispatch_ok(d) ⟺ (seat.single_table(d) ∧ seat.roles_closed(d) ∧ seat.refs_registered(d) ∧ seat.retired_absent(d))
axiom F_SEAT_02 (seat_Dispatches : List SId) : (∀ d : SId, (d ∈ seat_Dispatches → (Iff (seat.dispatch_ok d) (And (And (And (seat.single_table d) (seat.roles_closed d)) (seat.refs_registered d)) (seat.retired_absent d)))))

-- [SEAT-03] 解析序与缺席律
--   原文：∀ s ∈ seat_Segments . (seat.resolved(s) → seat.source_closed(s)) ∧ (¬ seat.resolved(s) → seat.reason_named(s))
axiom F_SEAT_03 (seat_Segments : List SId) : (∀ s : SId, (s ∈ seat_Segments → (And ((seat.resolved s) → (seat.source_closed s)) ((Not (seat.resolved s)) → (seat.reason_named s)))))

-- [SEAT-04] 探活判据律
--   原文：∀ p ∈ seat_Probes . (seat.probe_result(p) ∈ seat_Results ∧ (seat.auth_failed(p) → (seat.probe_result(p) = seat.key_expired ∨ seat.probe_result(p) = seat.key_invalid)))
axiom F_SEAT_04 (seat_Probes seat_Results : List SId) : (∀ p : SId, (p ∈ seat_Probes → (And ((seat.probe_result p) ∈ seat_Results) ((seat.auth_failed p) → (Or (Eq (seat.probe_result p) seat.key_expired) (Eq (seat.probe_result p) seat.key_invalid))))))

-- [SEAT-05] 克隆态教义律
--   原文：∀ d ∈ seat_Dispatches . (¬ seat.table_present(d) → (seat.seat_count(d) = seat.zero ∧ seat.absent_named(d))) ∧ (seat.table_present(d) ∧ ¬ seat.access_present(d) → seat.rejected(d))
axiom F_SEAT_05 (seat_Dispatches : List SId) : (∀ d : SId, (d ∈ seat_Dispatches → (And ((Not (seat.table_present d)) → (And (Eq (seat.seat_count d) seat.zero) (seat.absent_named d))) ((And (seat.table_present d) (Not (seat.access_present d))) → (seat.rejected d)))))
