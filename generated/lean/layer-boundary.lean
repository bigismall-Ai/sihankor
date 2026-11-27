/-
  自动生成：py/lean_sketch.py（勿手改）｜书：layer-boundary｜公式 25 条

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

  本册改写/降级 9 处（逐条注释在公理上方）：
    · ONT-01：type 注记 `In : …` 不是 Lean 类型，整枝略去
    · ONT-01：type 注记 `Out : …` 不是 Lean 类型，整枝略去
    · ONT-01：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
    · ONT-02：谓词与 0/1 比大小按特征函数读法（符号表 note 已声明两读同义）
    · ONT-04：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
    · ONT-05：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
    · ONT-08：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
    · ONT-24：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · ONT-27：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom Pair : U → U → U
axiom uBool : U → Prop
axiom uGe : U → U → Prop

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom D : U
axiom I : U
axiom In : U → U
axiom L : U
axiom Out : U → U
axiom Raw : U
axiom Rep : U → Prop
axiom accepts : U → Prop
axiom after : U → U → U
axiom bridge : U → U → Prop
axiom canon : U → U
axiom check : U → U
axiom comp : U → Prop
axiom compose : U → U
axiom connect : U → U → Prop
axiom consumed : U → U
axiom u_convert : U → Prop  -- 原 convert
axiom declared : U → Prop
axiom dev.record : U → U → U → U
axiom dst : U → U
axiom edge : U → U → Prop
axiom edge.all : U → U
axiom effect : U → Prop
axiom exec : U → Prop
axiom gate : U → U
axiom gateway : U → U
axiom gen : U → U
axiom hash : U → U
axiom id_unit : U  -- 原 id
axiom impl : U → U
axiom imports : U → U
axiom live : U → Prop
axiom nil : U
axiom normalize : U → Prop
axiom out : U → U
axiom param : U → Prop
axiom passed : U → Prop
axiom plan.component : U → Prop
axiom plan.of : U → U
axiom plate : U → U
axiom project : U → Prop
axiom pure : U → Prop
axiom red : U → Prop
axiom sig : U → U
axiom spec : U → U
axiom src : U → U
axiom unc : U → U
axiom verdict : U → U

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [ONT-01] 基础件带口
--   原文：(In : I → Fmt) ∧ (Out : I → Fmt) ∧ sig(i) = (In(i), Out(i))
--   注：type 注记 `In : …` 不是 Lean 类型，整枝略去
--   注：type 注记 `Out : …` 不是 Lean 类型，整枝略去
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
axiom F_ONT_01 (i : U) : (Eq (sig i) (Pair (In i) (Out i)))

-- [ONT-02] 设备不认兄弟
--   原文：imports(d) ⊆ I ∧ edge(D, D) = 0
--   注：谓词与 0/1 比大小按特征函数读法（符号表 note 已声明两读同义）
axiom F_ONT_02 (d : U) : (And (Subset (imports d) I) (Not (edge D D)))

-- [ONT-03] 总台独拼
--   原文：compose(c) = gateway(plan.of(c)) ∧ plan.of(c) ⊆ D
axiom F_ONT_03 (c : U) : (And (Eq (compose c) (gateway (plan.of c))) (Subset (plan.of c) D))

-- [ONT-04] 口对不上不接
--   原文：connect(dj, dk) ⟺ Out(dj) = In(dk) ∨ ∃ i . sig(i) = (Out(dj), In(dk))
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
axiom F_ONT_04 (dj dk : U) : (Iff (connect dj dk) (Or (Eq (Out dj) (In dk)) (∃ i : U, (Eq (sig i) (Pair (Out dj) (In dk))))))

-- [ONT-05] 桥即基础件
--   原文：∀ f1 . ∀ f2 . bridge(f1, f2) → ∃ i . sig(i) = (f1, f2)
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ONT_05 : (∀ f1 : U, (∀ f2 : U, ((bridge f1 f2) → (∃ i : U, (Eq (sig i) (Pair f1 f2))))))

-- [ONT-06] 换形可逆
--   原文：convert(i) → ∃ j . after(j, i) = id
--   注：`convert` 是 Lean 先占名，译作 `u_convert`
--   注：`id` 是 Lean 先占名，译作 `id_unit`
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ONT_06 (i : U) : ((u_convert i) → (∃ j : U, (Eq (after j i) id_unit)))

-- [ONT-07] 投影归一幂等
--   原文：(project(i) ∨ normalize(i)) → after(i, i) = i
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ONT_07 (i : U) : ((Or (project i) (normalize i)) → (Eq (after i i) i))

-- [ONT-08] 效应只读世界
--   原文：effect(i) → sig(i) = (nil, Raw)
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ONT_08 (i : U) : ((effect i) → (Eq (sig i) (Pair nil Raw)))

-- [ONT-09] 表示态射生成元
--   原文：(convert(i) ∨ project(i) ∨ normalize(i)) → i ∈ I ∧ Rep(i)
--   注：`convert` 是 Lean 先占名，译作 `u_convert`
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ONT_09 (i : U) : ((Or (Or (u_convert i) (project i)) (normalize i)) → (And (Mem i I) (Rep i)))

-- [ONT-10] 组件三件齐
--   原文：comp(c) ⟺ plan.component(c) ∧ param(c) ∧ accepts(c)
axiom F_ONT_10 (c : U) : (Iff (comp c) (And (And (plan.component c) (param c)) (accepts c)))

-- [ONT-11] 组件内部只搬信息
--   原文：∀ c . ∀ e . e ∈ edge.all(plan.of(c)) → Rep(e)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ONT_11 : (∀ c : U, (∀ e : U, ((Mem e (edge.all (plan.of c))) → (Rep e))))

-- [ONT-12] 无输入即效应
--   原文：effect(i) ⟺ In(i) = nil
axiom F_ONT_12 (i : U) : (Iff (effect i) (Eq (In i) nil))

-- [ONT-15] 计划排的都是设备
--   原文：plan.component(c) ⟺ plan.of(c) ⊆ D
axiom F_ONT_15 (c : U) : (Iff (plan.component c) (Subset (plan.of c) D))

-- [ONT-16] 参数即规格非空
--   原文：param(c) ⟺ spec(c) ≠ nil
axiom F_ONT_16 (c : U) : (Iff (param c) (Ne (spec c) nil))

-- [ONT-17] 验收即挂门
--   原文：accepts(c) ⟺ gate(c) ≠ nil
axiom F_ONT_17 (c : U) : (Iff (accepts c) (Ne (gate c) nil))

-- [ONT-18] 换形即口不同且可逆
--   原文：convert(i) ⟺ In(i) ≠ Out(i) ∧ ∃ j . after(j, i) = id
--   注：`convert` 是 Lean 先占名，译作 `u_convert`
--   注：`id` 是 Lean 先占名，译作 `id_unit`
axiom F_ONT_18 (i : U) : (Iff (u_convert i) (And (Ne (In i) (Out i)) (∃ j : U, (Eq (after j i) id_unit))))

-- [ONT-19] 投影即同口且幂等
--   原文：project(i) ⟺ In(i) = Out(i) ∧ after(i, i) = i
axiom F_ONT_19 (i : U) : (Iff (project i) (And (Eq (In i) (Out i)) (Eq (after i i) i)))

-- [ONT-20] 归一即输出规范且幂等
--   原文：normalize(i) ⟺ canon(out(i)) = out(i) ∧ after(i, i) = i
axiom F_ONT_20 (i : U) : (Iff (normalize i) (And (Eq (canon (out i)) (out i)) (Eq (after i i) i)))

-- [ONT-21] 桥接两形
--   原文：bridge(f1, f2) ⟺ ∃ i . convert(i) ∧ In(i) = f1 ∧ Out(i) = f2
--   注：`convert` 是 Lean 先占名，译作 `u_convert`
axiom F_ONT_21 (f1 f2 : U) : (Iff (bridge f1 f2) (∃ i : U, (And (And (u_convert i) (Eq (In i) f1)) (Eq (Out i) f2))))

-- [ONT-22] 执行必入账
--   原文：exec(c) → ∀ d . d ∈ plan.of(c) → dev.record(d, hash(consumed(d)), hash(out(d))) ∈ L
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ONT_22 (c : U) : ((exec c) → (∀ d : U, ((Mem d (plan.of c)) → (Mem (dev.record d (hash (consumed d)) (hash (out d))) L))))

-- [ONT-23] 验收不过不通过
--   原文：passed(c) → verdict(gate(c)) = pass
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ONT_23 (c pass : U) : ((passed c) → (Eq (verdict (gate c)) pass))

-- [ONT-24] 纯设备不缩小不确定度
--   原文：pure(d) → unc(out(d)) ≥ unc(consumed(d))
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ONT_24 (d : U) : ((pure d) → (uGe (unc (out d)) (unc (consumed d))))

-- [ONT-25] 结构谓词只以声明数据住册
--   原文：declared(p) → check(p) = gen(p)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ONT_25 (p : U) : ((declared p) → (Eq (check p) (gen p)))

-- [ONT-26] 活边即谓词红
--   原文：red(p) ⟺ ∃ e . live(e) ∧ src(e) ∈ A ∧ dst(e) ∈ B
axiom F_ONT_26 (p A B : U) : (Iff (red p) (∃ e : U, (And (And (live e) (Mem (src e) A)) (Mem (dst e) B))))

-- [ONT-27] 铭牌与实现同键
--   原文：plate(k) → impl(k)
--   注：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_ONT_27 (k : U) : ((uBool (plate k)) → (uBool (impl k)))
