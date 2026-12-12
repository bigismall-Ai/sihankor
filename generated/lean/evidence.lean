/-
  自动生成：py/lean_sketch.py（勿手改）｜书：evidence｜公式 10 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SClaim SContent SEvidence SForm SId SState SVerdict : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom SEvidence : Type
axiom SForm : Type
axiom SId : Type
axiom SState : Type
axiom SVerdict : Type

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom authref : SId → SContent
axiom blocked : SId → Prop
axiom cited_pass : SEvidence → Prop
axiom clean : SContent → Prop
axiom count : List SContent → Nat
axiom declared.val : SContent → SContent
axiom delivered_ok : SId → Prop
axiom ev : List SEvidence → SClaim → SVerdict
axiom evidence : SState → List SEvidence
axiom exec_form : SEvidence → SForm
axiom executor : SClaim → SId
axiom exp : SContent → SContent
axiom fail : SVerdict
axiom gate : SClaim → SClaim
axiom gdc.bytes : SContent → SContent
axiom gdc.canon : SContent → SContent
axiom gdc.decode : SContent → SContent
axiom held : SContent → Prop
axiom impl.form : SId → SForm
axiom key : SContent → SContent
axiom lock : SContent → SContent
axiom map : SId → SId
axiom map.entries : SId → List SContent
axiom mapbytes : SId → SContent
axiom measured : SContent → SContent
axiom obs : SContent → SContent
axiom output_match : SEvidence → Prop
axiom owner : SClaim → SId
axiom owner_live : SContent → Prop
axiom pass : SVerdict
axiom passed : SClaim → Prop
axiom probes : SId → List SContent
axiom producer : SEvidence → SId
axiom ready : SId → Prop
axiom real : SForm
axiom refs : SClaim → List SEvidence
axiom regbytes : SId → SContent
axiom signoff : SId → SContent
axiom src.events : SId → List SContent
axiom state : SClaim → SState
axiom unknown : SVerdict
axiom z7.findings : SId → SId → List SContent
axiom z7.green : SId → Prop
axiom zero_write : SId → Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [EVI-01] 证据三值
--   原文：ev(z, claim) = pass ∨ ev(z, claim) = fail ∨ ev(z, claim) = unknown
axiom F_EVI_01 (z : List SEvidence) (claim : SClaim) : (Or (Or (Eq (ev z claim) pass) (Eq (ev z claim) fail)) (Eq (ev z claim) unknown))

-- [EVI-02] 生产者不得自证
--   原文：producer(e) ≠ owner(claim) ∧ producer(e) ≠ executor(claim)
axiom F_EVI_02 (e : SEvidence) (claim : SClaim) : (And (Ne (producer e) (owner claim)) (Ne (producer e) (executor claim)))

-- [EVI-03] 状态只存引用
--   原文：evidence(state(z)) ⊆ refs(z)
axiom F_EVI_03 (z : SClaim) : (∀ sub1 : SEvidence, (sub1 ∈ (evidence (state z)) → sub1 ∈ (refs z)))

-- [EVI-04] 验收吃证据
--   原文：passed(c) → ev(refs(gate(c)), gate(c)) = pass
axiom F_EVI_04 (c : SClaim) : ((passed c) → (Eq (ev (refs (gate c)) (gate c)) pass))

-- [EVI-05] 凭据非伪证
--   原文：cited_pass(e) → (exec_form(e) = real ∧ output_match(e))
axiom F_EVI_05 (e : SEvidence) : ((cited_pass e) → (And (Eq (exec_form e) real) (output_match e)))

-- [EVI-06] 就绪即真证
--   原文：ready(r) → (impl.form(r) = real ∧ zero_write(r) ∧ ¬blocked(r) ∧ (∀ c . c ∈ probes(r) → measured(c) = declared.val(c)))
axiom F_EVI_06 (r : SId) : ((ready r) → (And (And (And (Eq (impl.form r) real) (zero_write r)) (Not (blocked r))) (∀ c : SContent, ((c ∈ (probes r)) → (Eq (measured c) (declared.val c))))))

-- [EVI-07] 交付据全
--   原文：delivered_ok(db) → (mapbytes(db) = regbytes(db) ∧ authref(db) = signoff(map(db)) ∧ (∀ e . e ∈ src.events(db) → (∃ m . m ∈ map.entries(map(db)) ∧ key(m) = key(e) ∧ (∀ m2 . m2 ∈ map.entries(map(db)) ∧ key(m2) = key(e) → m2 = m))))
axiom F_EVI_07 (db : SId) : ((delivered_ok db) → (And (And (Eq (mapbytes db) (regbytes db)) (Eq (authref db) (signoff (map db)))) (∀ e : SContent, ((e ∈ (src.events db)) → (∃ m : SContent, (And (And (m ∈ (map.entries (map db))) (Eq (key m) (key e))) (∀ m2 : SContent, ((And (m2 ∈ (map.entries (map db))) (Eq (key m2) (key e))) → (Eq m2 m)))))))))

-- [EVI-08] 探针无错即对表
--   原文：clean(p) → (obs(p) = exp(p) ∧ held(lock(p)) ∧ owner_live(lock(p)))
axiom F_EVI_08 (p : SContent) : ((clean p) → (And (And (Eq (obs p) (exp p)) (held (lock p))) (owner_live (lock p))))

-- [EVI-09] 闸绿即全空
--   原文：∀ r . z7.green(r) ⟺ (∀ l . l ∈ z7_layers → count(z7.findings(r, l)) = 0)
axiom F_EVI_09 (z7_layers : List SId) : (∀ r : SId, (Iff (z7.green r) (∀ l : SId, ((l ∈ z7_layers) → (Eq (count (z7.findings r l)) 0)))))

-- [EVI-10] 金标逐字节
--   原文：∀ c . c ∈ Gdc → (gdc.canon(gdc.decode(c)) = gdc.bytes(c) ∧ gdc.decode(gdc.bytes(c)) = gdc.decode(c))
axiom F_EVI_10 (Gdc : List SContent) : (∀ c : SContent, ((c ∈ Gdc) → (And (Eq (gdc.canon (gdc.decode c)) (gdc.bytes c)) (Eq (gdc.decode (gdc.bytes c)) (gdc.decode c)))))
