/-
  自动生成：py/lean_sketch.py（勿手改）｜书：roundtrip-closure｜公式 12 条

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

  本册改写/降级 1 处（逐条注释在公理上方）：
    · RT-03：算子 `∪` 在论域上不可见，译作桩 `uUnion`（只保元数）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom uUnion : U → U → U

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom M : U
axiom aligned : U → Prop
axiom canon : U → U
axiom covered : U → Prop
axiom cur : U → U
axiom disp.derived : U → Prop
axiom disp.move : U → U → U → Prop
axiom disp.pending : U → Prop
axiom disp.record : U → U → U → U
axiom disp.signed : U → Prop
axiom form.of : U → U
axiom hash : U → U
axiom logged : U → Prop
axiom minted : U → Prop
axiom prov : U → U
axiom resolvable : U → Prop
axiom smuggle : U → Prop
axiom src : U → U
axiom stale.test : U → Prop
axiom syms : U → U
axiom terms : U → U
axiom trace : U → U
axiom view : U → U

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [RT-01] 溯源钉版本
--   原文：src(form) ⊆ M ∧ prov(form) = hash(canon(material))
axiom F_RT_01 (form material : U) : (And (Subset (src form) M) (Eq (prov form) (hash (canon material))))

-- [RT-02] 覆盖
--   原文：∀ m . minted(m) → ∃ v . m ∈ trace(v)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_RT_02 : (∀ m : U, ((minted m) → (∃ v : U, (Mem m (trace v)))))

-- [RT-03] 无走私
--   原文：∀ v . terms(v) ⊆ terms(src(form.of(v))) ∪ syms(form.of(v))
--   注：算子 `∪` 在论域上不可见，译作桩 `uUnion`（只保元数）
axiom F_RT_03 : (∀ v : U, (Subset (terms v) (uUnion (terms (src (form.of v))) (syms (form.of v)))))

-- [RT-04] 回指可解
--   原文：∀ v . resolvable(trace(v))
axiom F_RT_04 : (∀ v : U, (resolvable (trace v)))

-- [RT-05] 新鲜
--   原文：stale.test(form) ⟺ prov(form) ≠ cur(material)
axiom F_RT_05 (form material : U) : (Iff (stale.test form) (Ne (prov form) (cur material)))

-- [RT-06] 翻译合拢
--   原文：aligned(form) ⟺ covered(src(form)) ∧ ¬smuggle(view(form)) ∧ ¬stale.test(form)
axiom F_RT_06 (form : U) : (Iff (aligned form) (And (And (covered (src form)) (Not (smuggle (view form)))) (Not (stale.test form))))

-- [RT-07] 炼过
--   原文：minted(m) ⟺ ∃ f . m ∈ src(f)
axiom F_RT_07 (m : U) : (Iff (minted m) (∃ f : U, (Mem m (src f))))

-- [RT-08] 覆盖
--   原文：covered(x) ⟺ ∀ m . minted(m) → m ∈ trace(x)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_RT_08 (x : U) : (Iff (covered x) (∀ m : U, ((minted m) → (Mem m (trace x)))))

-- [RT-09] 回指可解
--   原文：resolvable(x) ⟺ trace(x) ⊆ src(x)
axiom F_RT_09 (x : U) : (Iff (resolvable x) (Subset (trace x) (src x)))

-- [RT-10] 走私词
--   原文：smuggle(v) ⟺ ∃ t . t ∈ terms(v) ∧ t ∉ syms(v) ∧ t ∉ terms(src(v))
axiom F_RT_10 (v : U) : (Iff (smuggle v) (∃ t : U, (And (And (Mem t (terms v)) (Not (Mem t (syms v)))) (Not (Mem t (terms (src v)))))))

-- [RT-11] 未签不得炼
--   原文：disp.pending(m) ∧ ¬disp.signed(m) → ¬disp.derived(m)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_RT_11 (m : U) : ((And (disp.pending m) (Not (disp.signed m))) → (Not (disp.derived m)))

-- [RT-12] 转移留痕
--   原文：disp.move(m, p, d) → logged(disp.record(m, p, d))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_RT_12 (m p d : U) : ((disp.move m p d) → (logged (disp.record m p d)))
