/-
  自动生成：py/lean_sketch.py（勿手改）｜书：evidence｜公式 10 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）；本册整册仍 fallback（5 条公式定不了类型）。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  混排：1 条公式出真类型（其中 0 条经 id→content coercion），其符号住 `Coerced` 命名空间；其余公式仍走旧译法（U 侧同名符号不混排）。
  本册 coercion 0 次（没有引用被取值的公式）。
  本册降级 3 处（只计仍走旧译法的公式，逐条注释在公理上方）：
    · EVI-06：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
    · EVI-07：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
    · EVI-09：数字字面量经 `uNum` 进论域（U 里没有原生数）

  骨架零件（旧译法侧，只保类型，不表达语义）：
    U : Type｜Mem Subset : U → U → Prop｜uNum Pair boolOf uBool｜uAdd…uGt
-/

set_option autoImplicit false

-- ── 骨架零件（旧译法侧）────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom uNum : Nat → U
axiom boolOf : Prop → U
axiom uBool : U → Prop

-- ── 旧译法符号表（U 侧）───────────────────────────────────
axiom authref : U → U
axiom blocked : U → Prop
axiom cited_pass : U → Prop
axiom clean : U → Prop
axiom count : U → U
axiom declared : U → Prop
axiom delivered : U → U
axiom entries : U → U
axiom ev : U → U → U
axiom evidence : U → U
axiom exec_form : U → U
axiom executor : U → U
axiom exp : U → U
axiom fail : U
axiom gdc.bytes : U → U
axiom gdc.canon : U → U
axiom gdc.decode : U → U
axiom held : U → Prop
axiom impl : U → Prop
axiom key : U → U
axiom live : U → Prop
axiom lock : U → U
axiom map : U → U
axiom mapbytes : U → U
axiom measured : U → U
axiom obs : U → U
axiom output_match : U → Prop
axiom owner : U → U
axiom pass : U
axiom probes : U → U
axiom producer : U → U
axiom ready : U → Prop
axiom real : U
axiom refs : U → U
axiom regbytes : U → U
axiom signoff : U → U
axiom src : U → U
axiom state : U → U
axiom unknown : U
axiom z7.findings : U → U → U
axiom z7.green : U → Prop
axiom zero_write : U → Prop

-- ── 真类型零件（core/law/sorts.toml）──────────────────────
axiom SClaim : Type
axiom SEvidence : Type
axiom SVerdict : Type

-- ── 真类型符号（Coerced 命名空间，与 U 侧隔离）─────────────
namespace Coerced
axiom ev : List SEvidence → SClaim → SVerdict
axiom gate : SClaim → SClaim
axiom pass : SVerdict
axiom passed : SClaim → Prop
axiom refs : SClaim → List SEvidence
end Coerced

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [EVI-01] 证据三值
--   原文：ev(z, claim) = pass ∨ ev(z, claim) = fail ∨ ev(z, claim) = unknown
axiom F_EVI_01 (z claim : U) : (Or (Or (Eq (ev z claim) pass) (Eq (ev z claim) fail)) (Eq (ev z claim) unknown))

-- [EVI-02] 生产者不得自证
--   原文：producer(e) ≠ owner(claim) ∧ producer(e) ≠ executor(claim)
axiom F_EVI_02 (e claim : U) : (And (Ne (producer e) (owner claim)) (Ne (producer e) (executor claim)))

-- [EVI-03] 状态只存引用
--   原文：evidence(state(z)) ⊆ refs(z)
axiom F_EVI_03 (z : U) : (Subset (evidence (state z)) (refs z))

-- [EVI-04] 验收吃证据（真类型）
--   原文：passed(c) → ev(refs(gate(c)), gate(c)) = pass
axiom F_EVI_04 (c : SClaim) : ((Coerced.passed c) → (Eq (Coerced.ev (Coerced.refs (Coerced.gate c)) (Coerced.gate c)) Coerced.pass))

-- [EVI-05] 凭据非伪证
--   原文：cited_pass(e) → (exec_form(e) = real ∧ output_match(e))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_EVI_05 (e : U) : ((cited_pass e) → (And (Eq (exec_form e) real) (output_match e)))

-- [EVI-06] 就绪即真证
--   原文：ready(r) → (impl(r) = real ∧ zero_write(r) ∧ ¬blocked(r) ∧ (∀ c . c ∈ probes(r) → measured(c) = declared(c)))
--   注：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_EVI_06 (r : U) : ((ready r) → (And (And (And (Eq (boolOf (impl r)) real) (zero_write r)) (Not (blocked r))) (∀ c : U, ((Mem c (probes r)) → (Eq (measured c) (boolOf (declared c)))))))

-- [EVI-07] 交付据全
--   原文：delivered(db) → (mapbytes(db) = regbytes(db) ∧ authref(db) = signoff(map(db)) ∧ (∀ e . e ∈ src(db) → (∃ m . m ∈ entries(map(db)) ∧ key(m) = key(e) ∧ (∀ m2 . m2 ∈ entries(map(db)) ∧ key(m2) = key(e) → m2 = m))))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
--   注：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
axiom F_EVI_07 (db : U) : ((uBool (delivered db)) → (And (And (Eq (mapbytes db) (regbytes db)) (Eq (authref db) (signoff (map db)))) (∀ e : U, ((Mem e (src db)) → (∃ m : U, (And (And (Mem m (entries (map db))) (Eq (key m) (key e))) (∀ m2 : U, ((And (Mem m2 (entries (map db))) (Eq (key m2) (key e))) → (Eq m2 m)))))))))

-- [EVI-08] 探针无错即对表
--   原文：clean(p) → (obs(p) = exp(p) ∧ held(lock(p)) ∧ live(owner(lock(p))))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_EVI_08 (p : U) : ((clean p) → (And (And (Eq (obs p) (exp p)) (held (lock p))) (live (owner (lock p)))))

-- [EVI-09] 闸绿即全空
--   原文：∀ r . z7.green(r) ⟺ (∀ l . l ∈ z7_layers → count(z7.findings(r, l)) = 0)
--   注：数字字面量经 `uNum` 进论域（U 里没有原生数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_EVI_09 (z7_layers : U) : (∀ r : U, (Iff (z7.green r) (∀ l : U, ((Mem l z7_layers) → (Eq (count (z7.findings r l)) (uNum 0))))))

-- [EVI-10] 金标逐字节
--   原文：∀ c . c ∈ Gdc → (gdc.canon(gdc.decode(c)) = gdc.bytes(c) ∧ gdc.decode(gdc.bytes(c)) = gdc.decode(c))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_EVI_10 (Gdc : U) : (∀ c : U, ((Mem c Gdc) → (And (Eq (gdc.canon (gdc.decode c)) (gdc.bytes c)) (Eq (gdc.decode (gdc.bytes c)) (gdc.decode c)))))
