/-
  自动生成：py/lean_sketch.py（勿手改）｜书：signoff｜公式 7 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。
  本册 coercion 2 次（id→content，引用被取值）；用过转换的公式：SGN-04。

  类型层零件（真类型，不是桩）：
    SContent SId : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom coerce_id_content : SId → SContent
noncomputable instance : Coe SId SContent := ⟨coerce_id_content⟩

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom sgn.allowed : SId → List SId
axiom sgn.delegated : SId → Prop
axiom sgn.digest : SId → SContent → SContent
axiom sgn.disp : SId → SId
axiom sgn.hash_of : SContent → SContent
axiom sgn.kinds : SId → List SId
axiom sgn.ok : SId → SId → Prop
axiom sgn.section_of : SId → SContent → SContent
axiom sgn.signed : SId → Prop
axiom sgn.tier : SId → SId

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [SGN-01] 处置闭集与全函数
--   原文：∀ v ∈ sgn_Changes . sgn.disp(v) ∈ sgn_Dispositions
axiom F_SGN_01 (sgn_Changes sgn_Dispositions : List SId) : (∀ v : SId, (v ∈ sgn_Changes → ((sgn.disp v) ∈ sgn_Dispositions)))

-- [SGN-02] 信号闭集双面绑
--   原文：sgn_Signals ⊆ sgn_SignalSet ∧ sgn_SignalSet ⊆ sgn_Signals
axiom F_SGN_02 (sgn_Signals sgn_SignalSet : List SId) : (And (∀ sub1 : SId, (sub1 ∈ sgn_Signals → sub1 ∈ sgn_SignalSet)) (∀ sub2 : SId, (sub2 ∈ sgn_SignalSet → sub2 ∈ sgn_Signals)))

-- [SGN-03] 变更种类不越档
--   原文：∀ e ∈ sgn_Events . sgn.signed(e) → sgn.kinds(e) ⊆ sgn.allowed(sgn.tier(e))
axiom F_SGN_03 (sgn_Events : List SId) : (∀ e : SId, (e ∈ sgn_Events → ((sgn.signed e) → (∀ sub1 : SId, (sub1 ∈ (sgn.kinds e) → sub1 ∈ (sgn.allowed (sgn.tier e)))))))

-- [SGN-04] 包摘要逐件重算
--   原文：∀ p ∈ sgn_Packets . ∀ k ∈ sgn_DigestKeys . sgn.digest(p, k) = sgn.hash_of(sgn.section_of(p, k))
axiom F_SGN_04 (sgn_Packets sgn_DigestKeys : List SId) : (∀ p : SId, (p ∈ sgn_Packets → (∀ k : SId, (k ∈ sgn_DigestKeys → (Eq (sgn.digest p k) (sgn.hash_of (sgn.section_of p k)))))))

-- [SGN-05] 证据七件合取门
--   原文：∀ e ∈ sgn_EvidenceEvents . sgn.signed(e) → (∀ i ∈ sgn_EvidenceItems . sgn.ok(e, i))
axiom F_SGN_05 (sgn_EvidenceEvents sgn_EvidenceItems : List SId) : (∀ e : SId, (e ∈ sgn_EvidenceEvents → ((sgn.signed e) → (∀ i : SId, (i ∈ sgn_EvidenceItems → (sgn.ok e i))))))

-- [SGN-06] 热集必有处置
--   原文：∀ h ∈ sgn_Hot . sgn.disp(h) ∈ sgn_Actions
axiom F_SGN_06 (sgn_Hot sgn_Actions : List SId) : (∀ h : SId, (h ∈ sgn_Hot → ((sgn.disp h) ∈ sgn_Actions)))

-- [SGN-07] 四类禁区不代签
--   原文：∀ x ∈ sgn_Forbidden . ¬ sgn.delegated(x)
axiom F_SGN_07 (sgn_Forbidden : List SId) : (∀ x : SId, (x ∈ sgn_Forbidden → (Not (sgn.delegated x))))
