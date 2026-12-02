/-
  自动生成：py/lean_sketch.py（勿手改）｜书：memory｜公式 15 条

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
    · MEM-02：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · MEM-03：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · MEM-04：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · MEM-08：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · MEM-08：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
    · MEM-08：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · MEM-08：算子 `<` 在论域上不可见，译作桩 `uLt`（只保元数）
    · MEM-14：数字字面量经 `uNum` 进论域（U 里没有原生数）
    · MEM-14：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom uNum : Nat → U
axiom uMul : U → U → U
axiom uLe : U → U → Prop
axiom uGe : U → U → Prop
axiom uLt : U → U → Prop
axiom uGt : U → U → Prop

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom J : U → U → U
axiom V : U → U → U
axiom V0 : U → U
axiom absent_after : U → Prop
axiom age : U → U → U
axiom argmin_value : U → U
axiom artifact_written : U → Prop
axiom candidates : U → U
axiom count : U → U
axiom decay : U → U → U → U
axiom decays : U → Prop
axiom declared : U → Prop
axiom declared_scope : U → Prop
axiom delete : U → Prop
axiom delivered : U → U
axiom dual_seat : U → U → Prop
axiom form_of : U → U
axiom higher_value : U → U → U
axiom inject : U → Prop
axiom len_each : U → U
axiom lesson : U → Prop
axiom max_len : U
axiom memory.active : U
axiom memory.quarantined : U
axiom merge_into : U → U → Prop
axiom named : U → Prop
axiom no_lesson : U → Prop
axiom not_evictable : U → Prop
axiom permanent : U → Prop
axiom present_before : U → Prop
axiom promote : U → Prop
axiom promoter : U → U
axiom proposal : U → Prop
axiom proposal_signed : U → Prop
axiom provenance : U → U
axiom rank : U → U → U
axiom req_count : U → U
axiom same : U → U → Prop
axiom scope_of : U → U
axiom share : U → U
axiom shrink_logged : U → Prop
axiom status : U → U
axiom status_before : U → U
axiom threshold_ok : U → U → U → U → Prop
axiom top : U → U → U
axiom trusted : U → Prop
axiom usage : U → U
axiom value_const : U → Prop
axiom write : U → Prop
axiom writer : U → U

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [MEM-01] 校准衰减
--   原文：V(m,t) = decay(V0(m), age(m,t), tau)
axiom F_MEM_01 (m t tau : U) : (Eq (V m t) (decay (V0 m) (age m t) tau))

-- [MEM-02] 容量淘汰
--   原文：count(calibration_set) ≤ K ∧ eviction_order = argmin_value(calibration_set)
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_MEM_02 (calibration_set K eviction_order : U) : (And (uLe (count calibration_set) K) (Eq eviction_order (argmin_value calibration_set)))

-- [MEM-03] 相似去重
--   原文：J(m,m2) ≥ theta_dup → merge_into(m,m2) ∧ kept = higher_value(m,m2)
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_MEM_03 (m m2 theta_dup kept : U) : ((uGe (J m m2) theta_dup) → (And (merge_into m m2) (Eq kept (higher_value m m2))))

-- [MEM-04] 注入配额
--   原文：injected = top(rank(q,m), N) ∧ len_each(injected) ≤ max_len ∧ share(injected) ≤ s
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_MEM_04 (injected q m N s : U) : (And (And (Eq injected (top (rank q m) N)) (uLe (len_each injected) max_len)) (uLe (share injected) s))

-- [MEM-05] 用途分层
--   原文：(usage(m) = audit ∨ usage(m) = control) → permanent(m) ∧ value_const(m) ∧ not_evictable(m) ∧ (usage(m) = calibration → decays(m))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_MEM_05 (m audit control calibration : U) : ((Or (Eq (usage m) audit) (Eq (usage m) control)) → (And (And (And (permanent m) (value_const m)) (not_evictable m)) ((Eq (usage m) calibration) → (decays m))))

-- [MEM-06] 判同双席
--   原文：same(m,m2) → dual_seat(m,m2) ∧ threshold_ok(m,m2,t_hi,t_lo)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_MEM_06 (m m2 t_hi t_lo : U) : ((same m m2) → (And (dual_seat m m2) (threshold_ok m m2 t_hi t_lo)))

-- [MEM-07] 点名删除
--   原文：(delete(x) → named(x)) ∧ ((present_before(x) ∧ absent_after(x)) → named(x)) ∧ (not_evictable(x) → ¬delete(x))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_MEM_07 (x : U) : (And (And ((delete x) → (named x)) ((And (present_before x) (absent_after x)) → (named x))) ((not_evictable x) → (Not (delete x))))

-- [MEM-08] 召回过取
--   原文：count(candidates(q)) ≤ cap ∧ (count(candidates(q)) ≥ req_count(q) * m ∨ cap < req_count(q) * m) ∧ (count(delivered(q)) ≥ req_count(q) ∨ shrink_logged(q))
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
--   注：算子 `*` 在论域上不可见，译作桩 `uMul`（只保元数）
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
--   注：算子 `<` 在论域上不可见，译作桩 `uLt`（只保元数）
axiom F_MEM_08 (q cap m : U) : (And (And (uLe (count (candidates q)) cap) (Or (uGe (count (candidates q)) (uMul (req_count q) m)) (uLt cap (uMul (req_count q) m)))) (Or (uGe (count (delivered q)) (req_count q)) (shrink_logged q)))

-- [MEM-09] 沉淀必提案
--   原文：lesson(s) → (proposal(s) ∧ (artifact_written(s) → proposal_signed(s)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_MEM_09 (s : U) : ((lesson s) → (And (proposal s) ((artifact_written s) → (proposal_signed s))))

-- [MEM-10] 知识形态闭集
--   原文：lesson(s) → (form_of(s) ∈ forms ∧ declared(forms))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_MEM_10 (s forms : U) : ((lesson s) → (And (Mem (form_of s) forms) (declared forms)))

-- [MEM-11] 无则不产
--   原文：no_lesson(s) → ¬proposal(s)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_MEM_11 (s : U) : ((no_lesson s) → (Not (proposal s)))

-- [MEM-12] 落位声明
--   原文：artifact_written(s) → (declared_scope(s) ∧ scope_of(s) ∈ scopes)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_MEM_12 (s scopes : U) : ((artifact_written s) → (And (declared_scope s) (Mem (scope_of s) scopes)))

-- [MEM-13] 写入隔离
--   原文：write(m) → (trusted(writer(m)) ∨ status(m) = memory.quarantined)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_MEM_13 (m : U) : ((write m) → (Or (trusted (writer m)) (Eq (status m) memory.quarantined)))

-- [MEM-14] 可信转正
--   原文：promote(m) → (status_before(m) = memory.quarantined ∧ count(provenance(m)) > 0 ∧ trusted(promoter(m)))
--   注：数字字面量经 `uNum` 进论域（U 里没有原生数）
--   注：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_MEM_14 (m : U) : ((promote m) → (And (And (Eq (status_before m) memory.quarantined) (uGt (count (provenance m)) (uNum 0))) (trusted (promoter m))))

-- [MEM-15] 注入只认活跃态
--   原文：inject(m) → status(m) = memory.active
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_MEM_15 (m : U) : ((inject m) → (Eq (status m) memory.active))
