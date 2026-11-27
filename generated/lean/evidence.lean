/-
  自动生成：py/lean_sketch.py（勿手改）｜书：evidence｜公式 5 条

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
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom cited_pass : U → Prop
axiom ev : U → U → U
axiom evidence : U → U
axiom exec_form : U → U
axiom executor : U → U
axiom gate : U → U
axiom output_match : U → Prop
axiom owner : U → U
axiom passed : U → Prop
axiom producer : U → U
axiom refs : U → U
axiom state : U → U

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [EVI-01] 证据三值
--   原文：ev(x, claim) = pass ∨ ev(x, claim) = fail ∨ ev(x, claim) = unknown
axiom F_EVI_01 (x claim pass fail unknown : U) : (Or (Or (Eq (ev x claim) pass) (Eq (ev x claim) fail)) (Eq (ev x claim) unknown))

-- [EVI-02] 生产者不得自证
--   原文：producer(e) ≠ owner(claim) ∧ producer(e) ≠ executor(claim)
axiom F_EVI_02 (e claim : U) : (And (Ne (producer e) (owner claim)) (Ne (producer e) (executor claim)))

-- [EVI-03] 状态只存引用
--   原文：evidence(state(x)) ⊆ refs(x)
axiom F_EVI_03 (x : U) : (Subset (evidence (state x)) (refs x))

-- [EVI-04] 验收吃证据
--   原文：passed(c) → ev(refs(gate(c)), gate(c)) = pass
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_EVI_04 (c pass : U) : ((passed c) → (Eq (ev (refs (gate c)) (gate c)) pass))

-- [EVI-05] 凭据非伪证
--   原文：cited_pass(e) → (exec_form(e) = real ∧ output_match(e))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_EVI_05 (e real : U) : ((cited_pass e) → (And (Eq (exec_form e) real) (output_match e)))
