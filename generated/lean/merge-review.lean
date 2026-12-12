/-
  自动生成：py/lean_sketch.py（勿手改）｜书：merge-review｜公式 6 条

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
axiom Mr_LowOn : Prop
axiom mr.all_reasons_cited : SId → Prop
axiom mr.conf : SId → SId
axiom mr.conf_low : SId → Prop
axiom mr.escalate : SId → Prop
axiom mr.exit_ok : SId → Prop
axiom mr.hash16_ok : SId → Prop
axiom mr.head_fixed : SId → Prop
axiom mr.head_type : SId → SId
axiom mr.human_verdict_blank : SId → Prop
axiom mr.ledger_ok : SId → Prop
axiom mr.lines_over : SId → Prop
axiom mr.material_ok : SId → Prop
axiom mr.msg_ok : SId → Prop
axiom mr.one_row : SId → Prop
axiom mr.provider_present : SId → Prop
axiom mr.sample_ok : SId → Prop
axiom mr.seat_of : SId → SId
axiom mr.seat_ok : SId → Prop
axiom mr.section_order_kept : SId → Prop
axiom mr.shape_ok : SId → Prop
axiom mr.six_sections : SId → Prop
axiom mr.touches_prefix : SId → Prop
axiom mr.verdict : SId → SId

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [MRV-01] 出口闭集律
--   原文：∀ r ∈ Mr_Outputs . mr.exit_ok(r) ⟺ (mr.verdict(r) ∈ Mr_Exits ∧ mr.conf(r) ∈ Mr_Confs ∧ mr.all_reasons_cited(r))
axiom F_MRV_01 (Mr_Outputs Mr_Exits Mr_Confs : List SId) : (∀ r : SId, (r ∈ Mr_Outputs → (Iff (mr.exit_ok r) (And (And ((mr.verdict r) ∈ Mr_Exits) ((mr.conf r) ∈ Mr_Confs)) (mr.all_reasons_cited r)))))

-- [MRV-02] 材料整装律
--   原文：∀ m ∈ Mr_Materials . mr.material_ok(m) ⟺ (mr.head_fixed(m) ∧ mr.section_order_kept(m) ∧ mr.six_sections(m))
axiom F_MRV_02 (Mr_Materials : List SId) : (∀ m : SId, (m ∈ Mr_Materials → (Iff (mr.material_ok m) (And (And (mr.head_fixed m) (mr.section_order_kept m)) (mr.six_sections m)))))

-- [MRV-03] 提交说明模板律
--   原文：∀ s ∈ Mr_Msgs . (mr.msg_ok(s) ⟺ (mr.head_type(s) ∈ Mr_Types ∧ mr.shape_ok(s))) ∧ (¬ mr.msg_ok(s) → mr.sample_ok(s))
axiom F_MRV_03 (Mr_Msgs Mr_Types : List SId) : (∀ s : SId, (s ∈ Mr_Msgs → (And (Iff (mr.msg_ok s) (And ((mr.head_type s) ∈ Mr_Types) (mr.shape_ok s))) ((Not (mr.msg_ok s)) → (mr.sample_ok s)))))

-- [MRV-04] 审阅席现役律
--   原文：∀ x ∈ Mr_Reviews . mr.seat_ok(x) ⟺ (mr.seat_of(x) = Mr_Seat ∧ mr.provider_present(x))
axiom F_MRV_04 (Mr_Reviews : List SId) (Mr_Seat : SId) : (∀ x : SId, (x ∈ Mr_Reviews → (Iff (mr.seat_ok x) (And (Eq (mr.seat_of x) Mr_Seat) (mr.provider_present x)))))

-- [MRV-05] 影子账只落不判律
--   原文：∀ x ∈ Mr_Reviews . mr.ledger_ok(x) ⟺ (mr.one_row(x) ∧ mr.hash16_ok(x) ∧ mr.human_verdict_blank(x))
axiom F_MRV_05 (Mr_Reviews : List SId) : (∀ x : SId, (x ∈ Mr_Reviews → (Iff (mr.ledger_ok x) (And (And (mr.one_row x) (mr.hash16_ok x)) (mr.human_verdict_blank x)))))

-- [MRV-06] 升级线触发律
--   原文：∀ x ∈ Mr_Reviews . mr.escalate(x) ⟺ (mr.touches_prefix(x) ∨ (Mr_LowOn ∧ mr.conf_low(x)) ∨ (Mr_OverLine > 0 ∧ mr.lines_over(x)))
axiom F_MRV_06 (Mr_Reviews : List SId) (Mr_OverLine : Nat) : (∀ x : SId, (x ∈ Mr_Reviews → (Iff (mr.escalate x) (Or (Or (mr.touches_prefix x) (And Mr_LowOn (mr.conf_low x))) (And (Mr_OverLine > 0) (mr.lines_over x))))))
