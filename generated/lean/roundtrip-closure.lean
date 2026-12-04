/-
  自动生成：py/lean_sketch.py（勿手改）｜书：roundtrip-closure｜公式 12 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SClaim SContent SId : Type  —— sorts.toml 里 params=0 的不透明种类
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

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom M : List SClaim
axiom aligned : List SClaim → Prop
axiom canon : SContent → SContent
axiom covered : List SClaim → Prop
axiom cur : SContent → SContent
axiom disp.derived : SId → Prop
axiom disp.move : SId → SContent → SContent → Prop
axiom disp.pending : SId → Prop
axiom disp.record : SId → SContent → SContent → SContent
axiom disp.signed : SId → Prop
axiom form.of : List SClaim → List SClaim
axiom hash : SContent → SContent
axiom logged : SContent → Prop
axiom mat_of : List SClaim → SContent
axiom minted : SClaim → Prop
axiom prov : List SClaim → SContent
axiom resolvable : List SClaim → Prop
axiom smuggle : List SClaim → Prop
axiom src : List SClaim → List SClaim
axiom stale.test : List SClaim → Prop
axiom syms : List SClaim → List SContent
axiom terms : List SClaim → List SContent
axiom trace : List SClaim → List SClaim
axiom view : List SClaim → List SClaim

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [RT-01] 溯源钉版本
--   原文：src(form) ⊆ M ∧ prov(form) = hash(canon(material))
axiom F_RT_01 (form : List SClaim) (material : SContent) : (And (∀ sub1 : SClaim, (sub1 ∈ (src form) → sub1 ∈ M)) (Eq (prov form) (hash (canon material))))

-- [RT-02] 覆盖
--   原文：∀ m . minted(m) → ∃ v . m ∈ trace(v)
axiom F_RT_02 : (∀ m : SClaim, ((minted m) → (∃ v : List SClaim, (m ∈ (trace v)))))

-- [RT-03] 无走私
--   原文：∀ v . terms(v) ⊆ terms(src(form.of(v))) ∪ syms(form.of(v))
axiom F_RT_03 : (∀ v : List SClaim, (∀ sub1 : SContent, (sub1 ∈ (terms v) → sub1 ∈ ((terms (src (form.of v))) ++ (syms (form.of v))))))

-- [RT-04] 回指可解
--   原文：∀ v . resolvable(trace(v))
axiom F_RT_04 : (∀ v : List SClaim, (resolvable (trace v)))

-- [RT-05] 新鲜
--   原文：stale.test(form) ⟺ prov(form) ≠ cur(mat_of(form))
axiom F_RT_05 (form : List SClaim) : (Iff (stale.test form) (Ne (prov form) (cur (mat_of form))))

-- [RT-06] 翻译合拢
--   原文：aligned(form) ⟺ covered(src(form)) ∧ ¬smuggle(view(form)) ∧ ¬stale.test(form)
axiom F_RT_06 (form : List SClaim) : (Iff (aligned form) (And (And (covered (src form)) (Not (smuggle (view form)))) (Not (stale.test form))))

-- [RT-07] 炼过
--   原文：minted(m) ⟺ ∃ f . m ∈ src(f)
axiom F_RT_07 (m : SClaim) : (Iff (minted m) (∃ f : List SClaim, (m ∈ (src f))))

-- [RT-08] 覆盖
--   原文：covered(x) ⟺ ∀ m . minted(m) → m ∈ trace(x)
axiom F_RT_08 (x : List SClaim) : (Iff (covered x) (∀ m : SClaim, ((minted m) → (m ∈ (trace x)))))

-- [RT-09] 回指可解
--   原文：resolvable(x) ⟺ trace(x) ⊆ src(x)
axiom F_RT_09 (x : List SClaim) : (Iff (resolvable x) (∀ sub1 : SClaim, (sub1 ∈ (trace x) → sub1 ∈ (src x))))

-- [RT-10] 走私词
--   原文：smuggle(v) ⟺ ∃ t . t ∈ terms(v) ∧ t ∉ syms(v) ∧ t ∉ terms(src(v))
axiom F_RT_10 (v : List SClaim) : (Iff (smuggle v) (∃ t : SContent, (And (And (t ∈ (terms v)) (¬ (t ∈ (syms v)))) (¬ (t ∈ (terms (src v)))))))

-- [RT-11] 未签不得炼
--   原文：disp.pending(m) ∧ ¬disp.signed(m) → ¬disp.derived(m)
axiom F_RT_11 (m : SId) : ((And (disp.pending m) (Not (disp.signed m))) → (Not (disp.derived m)))

-- [RT-12] 转移留痕
--   原文：disp.move(m, p, d) → logged(disp.record(m, p, d))
axiom F_RT_12 (m : SId) (p d : SContent) : ((disp.move m p d) → (logged (disp.record m p d)))
