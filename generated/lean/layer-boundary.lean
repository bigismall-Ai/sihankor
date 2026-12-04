/-
  自动生成：py/lean_sketch.py（勿手改）｜书：layer-boundary｜公式 25 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SClaim SContent SId SVerdict : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom SVerdict : Type

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom D : List SId
axiom I : List SId
axiom In : SId → SContent
axiom L : List SContent
axiom Out : SId → SContent
axiom Raw : SContent
axiom Rep : SId → Prop
axiom accepts : SClaim → Prop
axiom after : SId → SId → SId
axiom bridge : SContent → SContent → Prop
axiom canon : SContent → SContent
axiom check : SContent → SClaim
axiom comp : SClaim → Prop
axiom compose : SClaim → SId
axiom connect : SId → SId → Prop
axiom consumed : SId → SContent
axiom u_convert : SId → Prop  -- 原 convert
axiom dev.record : SId → SContent → SContent → SContent
axiom dst : List SClaim → List SClaim
axiom edge : SId → SId → Prop
axiom effect : SId → Prop
axiom exec : SClaim → Prop
axiom gate : SClaim → SClaim
axiom gateway : List SId → SId
axiom gen : SContent → SClaim
axiom hash : SContent → SContent
axiom id_unit : SId  -- 原 id
axiom impl : SId → Prop
axiom imports : SId → List SId
axiom live : List SClaim → Prop
axiom nil : SContent
axiom none : SClaim
axiom normalize : SId → Prop
axiom out : SId → SContent
axiom param : SClaim → Prop
axiom pass : SVerdict
axiom passed : SClaim → Prop
axiom plan.component : SClaim → Prop
axiom plan.of : SClaim → List SId
axiom plate : SId → Prop
axiom project : SId → Prop
axiom pure : SId → Prop
axiom red : SId → Prop
axiom registered : SContent → Prop
axiom sig : SId → Prod SContent SContent
axiom spec : SClaim → SContent
axiom src : List SClaim → List SClaim
axiom step.all : List SId → List SId
axiom unc : SContent → Rat
axiom verdict : SClaim → SVerdict

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [ONT-01] 基础件带口
--   原文：sig(i) = (In(i), Out(i))
axiom F_ONT_01 (i : SId) : (Eq (sig i) (Prod.mk (In i) (Out i)))

-- [ONT-02] 设备不认兄弟
--   原文：imports(d) ⊆ I ∧ ¬∃ x . ∃ y . (x ∈ D ∧ y ∈ D ∧ edge(x, y))
axiom F_ONT_02 (d : SId) : (And (∀ sub1 : SId, (sub1 ∈ (imports d) → sub1 ∈ I)) (Not (∃ x : SId, (∃ y : SId, (And (And (x ∈ D) (y ∈ D)) (edge x y))))))

-- [ONT-03] 总台独拼
--   原文：compose(c) = gateway(plan.of(c)) ∧ plan.of(c) ⊆ D
axiom F_ONT_03 (c : SClaim) : (And (Eq (compose c) (gateway (plan.of c))) (∀ sub1 : SId, (sub1 ∈ (plan.of c) → sub1 ∈ D)))

-- [ONT-04] 口对不上不接
--   原文：connect(dj, dk) ⟺ Out(dj) = In(dk) ∨ ∃ i . sig(i) = (Out(dj), In(dk))
axiom F_ONT_04 (dj dk : SId) : (Iff (connect dj dk) (Or (Eq (Out dj) (In dk)) (∃ i : SId, (Eq (sig i) (Prod.mk (Out dj) (In dk))))))

-- [ONT-05] 桥即基础件
--   原文：∀ f1 . ∀ f2 . bridge(f1, f2) → ∃ i . sig(i) = (f1, f2)
axiom F_ONT_05 : (∀ f1 : SContent, (∀ f2 : SContent, ((bridge f1 f2) → (∃ i : SId, (Eq (sig i) (Prod.mk f1 f2))))))

-- [ONT-06] 换形可逆
--   原文：convert(i) → ∃ j . after(j, i) = id
axiom F_ONT_06 (i : SId) : ((u_convert i) → (∃ j : SId, (Eq (after j i) id_unit)))

-- [ONT-07] 投影归一幂等
--   原文：(project(i) ∨ normalize(i)) → after(i, i) = i
axiom F_ONT_07 (i : SId) : ((Or (project i) (normalize i)) → (Eq (after i i) i))

-- [ONT-08] 效应只读世界
--   原文：effect(i) → sig(i) = (nil, Raw)
axiom F_ONT_08 (i : SId) : ((effect i) → (Eq (sig i) (Prod.mk nil Raw)))

-- [ONT-09] 表示态射生成元
--   原文：(convert(i) ∨ project(i) ∨ normalize(i)) → i ∈ I ∧ Rep(i)
axiom F_ONT_09 (i : SId) : ((Or (Or (u_convert i) (project i)) (normalize i)) → (And (i ∈ I) (Rep i)))

-- [ONT-10] 组件三件齐
--   原文：comp(c) ⟺ plan.component(c) ∧ param(c) ∧ accepts(c)
axiom F_ONT_10 (c : SClaim) : (Iff (comp c) (And (And (plan.component c) (param c)) (accepts c)))

-- [ONT-11] 组件内部只搬信息
--   原文：∀ c . ∀ e . e ∈ step.all(plan.of(c)) → Rep(e)
axiom F_ONT_11 : (∀ c : SClaim, (∀ e : SId, ((e ∈ (step.all (plan.of c))) → (Rep e))))

-- [ONT-12] 无输入即效应
--   原文：effect(i) ⟺ In(i) = nil
axiom F_ONT_12 (i : SId) : (Iff (effect i) (Eq (In i) nil))

-- [ONT-15] 计划排的都是设备
--   原文：plan.component(c) ⟺ plan.of(c) ⊆ D
axiom F_ONT_15 (c : SClaim) : (Iff (plan.component c) (∀ sub1 : SId, (sub1 ∈ (plan.of c) → sub1 ∈ D)))

-- [ONT-16] 参数即规格非空
--   原文：param(c) ⟺ spec(c) ≠ nil
axiom F_ONT_16 (c : SClaim) : (Iff (param c) (Ne (spec c) nil))

-- [ONT-17] 验收即挂门
--   原文：accepts(c) ⟺ gate(c) ≠ none
axiom F_ONT_17 (c : SClaim) : (Iff (accepts c) (Ne (gate c) none))

-- [ONT-18] 换形即口不同且可逆
--   原文：convert(i) ⟺ In(i) ≠ Out(i) ∧ ∃ j . after(j, i) = id
axiom F_ONT_18 (i : SId) : (Iff (u_convert i) (And (Ne (In i) (Out i)) (∃ j : SId, (Eq (after j i) id_unit))))

-- [ONT-19] 投影即同口且幂等
--   原文：project(i) ⟺ In(i) = Out(i) ∧ after(i, i) = i
axiom F_ONT_19 (i : SId) : (Iff (project i) (And (Eq (In i) (Out i)) (Eq (after i i) i)))

-- [ONT-20] 归一即输出规范且幂等
--   原文：normalize(i) ⟺ canon(out(i)) = out(i) ∧ after(i, i) = i
axiom F_ONT_20 (i : SId) : (Iff (normalize i) (And (Eq (canon (out i)) (out i)) (Eq (after i i) i)))

-- [ONT-21] 桥接两形
--   原文：bridge(f1, f2) ⟺ ∃ i . convert(i) ∧ In(i) = f1 ∧ Out(i) = f2
axiom F_ONT_21 (f1 f2 : SContent) : (Iff (bridge f1 f2) (∃ i : SId, (And (And (u_convert i) (Eq (In i) f1)) (Eq (Out i) f2))))

-- [ONT-22] 执行必入账
--   原文：exec(c) → ∀ d . d ∈ plan.of(c) → dev.record(d, hash(consumed(d)), hash(out(d))) ∈ L
axiom F_ONT_22 (c : SClaim) : ((exec c) → (∀ d : SId, ((d ∈ (plan.of c)) → ((dev.record d (hash (consumed d)) (hash (out d))) ∈ L))))

-- [ONT-23] 验收不过不通过
--   原文：passed(c) → verdict(gate(c)) = pass
axiom F_ONT_23 (c : SClaim) : ((passed c) → (Eq (verdict (gate c)) pass))

-- [ONT-24] 纯设备不缩小不确定度
--   原文：pure(d) → unc(out(d)) ≥ unc(consumed(d))
axiom F_ONT_24 (d : SId) : ((pure d) → ((unc (out d)) ≥ (unc (consumed d))))

-- [ONT-25] 结构谓词只以声明数据住册
--   原文：registered(p) → check(p) = gen(p)
axiom F_ONT_25 (p : SContent) : ((registered p) → (Eq (check p) (gen p)))

-- [ONT-26] 活边即谓词红
--   原文：red(p) ⟺ ∃ e . live(e) ∧ src(e) ∈ A ∧ dst(e) ∈ B
axiom F_ONT_26 (p : SId) (A B : List (List SClaim)) : (Iff (red p) (∃ e : List SClaim, (And (And (live e) ((src e) ∈ A)) ((dst e) ∈ B))))

-- [ONT-27] 铭牌与实现同键
--   原文：plate(k) → impl(k)
axiom F_ONT_27 (k : SId) : ((plate k) → (impl k))
