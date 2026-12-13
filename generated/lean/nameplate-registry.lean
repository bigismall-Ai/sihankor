/-
  自动生成：py/lean_sketch.py（勿手改）｜书：nameplate-registry｜公式 16 条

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
    · NPL-01：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom Pair : U → U → U

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom u_Acc : U → U  -- 原 Acc
axiom In : U → U
axiom Out : U → U
axiom Registry : U
axiom u_admit : U → Prop  -- 原 admit
axiom allow : U
axiom ask : U
axiom audit.run : U → Prop
axiom auto : U → Prop
axiom canon : U → U
axiom catalog_immutable : U → Prop
axiom catalog_read : U → Prop
axiom catalog_versioned : U → Prop
axiom coexist : U → U → Prop
axiom decided_by : U → U → U
axiom deny : U
axiom dup : U → U → Prop
axiom gate : U → U
axiom human : U → U → Prop
axiom id_of : U → U
axiom in_catalog : U → Prop
axiom merge : U → U → Prop
axiom needs_human : U → Prop
axiom nil : U
axiom parseable : U → Prop
axiom path_blocked : U → Prop
axiom path_stopped : U → Prop
axiom path_switched : U → Prop
axiom perm_conflict : U → U → Prop
axiom perm_verdict : U → U
axiom plate_of : U → U
axiom prov : U → U
axiom register : U → Prop
axiom sig : U → U
axiom spec : U → U
axiom stored : U → Prop
axiom stricter_of : U → U → U
axiom tide.process : U

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [NPL-01] 铭牌三格
--   原文：plate_of(i) = (sig(i), spec(i), prov(i))
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
axiom F_NPL_01 (i : U) : (Eq (plate_of i) (Pair (sig i) (Pair (spec i) (prov i))))

-- [NPL-02] 机械判重
--   原文：dup(i, j) ⟺ admit(i) ∧ admit(j) ∧ id_of(i) = id_of(j)
--   注：`admit` 是 Lean 先占名，译作 `u_admit`
axiom F_NPL_02 (i j : U) : (Iff (dup i j) (And (And (u_admit i) (u_admit j)) (Eq (id_of i) (id_of j))))

-- [NPL-04] 合法共存
--   原文：admit(i) ∧ admit(j) ∧ In(i) = In(j) ∧ Out(i) = Out(j) ∧ Acc(i) ≠ Acc(j) → coexist(i, j)
--   注：`admit` 是 Lean 先占名，译作 `u_admit`
--   注：`Acc` 是 Lean 先占名，译作 `u_Acc`
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_NPL_04 (i j : U) : ((And (And (And (And (u_admit i) (u_admit j)) (Eq (In i) (In j))) (Eq (Out i) (Out j))) (Ne (u_Acc i) (u_Acc j))) → (coexist i j))

-- [NPL-05] 三硬规则
--   原文：¬admit(i) → ¬register(i) ∧ ¬auto(i)
--   注：`admit` 是 Lean 先占名，译作 `u_admit`
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_NPL_05 (i : U) : ((Not (u_admit i)) → (And (Not (register i)) (Not (auto i))))

-- [NPL-06] 双钩
--   原文：dedup = gate(reg) ∧ audit.run(tide.process)
axiom F_NPL_06 (dedup reg : U) : (And (Eq dedup (gate reg)) (audit.run tide.process))

-- [NPL-08] 可共存
--   原文：coexist(i, j) ⟺ admit(i) ∧ admit(j) ∧ ¬dup(i, j)
--   注：`admit` 是 Lean 先占名，译作 `u_admit`
axiom F_NPL_08 (i j : U) : (Iff (coexist i j) (And (And (u_admit i) (u_admit j)) (Not (dup i j))))

-- [NPL-09] 合并即判重
--   原文：merge(i, j) ⟺ dup(i, j)
axiom F_NPL_09 (i j : U) : (Iff (merge i j) (dup i j))

-- [NPL-10] 人裁
--   原文：human(i, j) ⟺ ¬admit(i) ∨ ¬admit(j)
--   注：`admit` 是 Lean 先占名，译作 `u_admit`
axiom F_NPL_10 (i j : U) : (Iff (human i j) (Or (Not (u_admit i)) (Not (u_admit j))))

-- [NPL-11] 可解析
--   原文：parseable(x) ⟺ canon(x) ≠ nil
axiom F_NPL_11 (x : U) : (Iff (parseable x) (Ne (canon x) nil))

-- [NPL-12] 可自动
--   原文：auto(i) ⟺ admit(i)
--   注：`admit` 是 Lean 先占名，译作 `u_admit`
axiom F_NPL_12 (i : U) : (Iff (auto i) (u_admit i))

-- [NPL-13] 未进册退人
--   原文：needs_human(i) ⟺ ¬admit(i)
--   注：`admit` 是 Lean 先占名，译作 `u_admit`
axiom F_NPL_13 (i : U) : (Iff (needs_human i) (Not (u_admit i)))

-- [NPL-14] 存下来的
--   原文：stored(r) ⟺ r ∈ Registry
axiom F_NPL_14 (r : U) : (Iff (stored r) (Mem r Registry))

-- [NPL-15] 未受信必过闸
--   原文：in_catalog(e) → parseable(e)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_NPL_15 (e : U) : ((in_catalog e) → (parseable e))

-- [NPL-16] 目录不可变
--   原文：catalog_read(c) → (catalog_immutable(c) ∧ catalog_versioned(c))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_NPL_16 (c : U) : ((catalog_read c) → (And (catalog_immutable c) (catalog_versioned c)))

-- [NPL-17] 权限判定序闭集
--   原文：(perm_verdict(r) = deny ∨ perm_verdict(r) = ask ∨ perm_verdict(r) = allow) ∧ (perm_conflict(r, s) → decided_by(r, s) = stricter_of(perm_verdict(r), perm_verdict(s)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_NPL_17 (r s : U) : (And (Or (Or (Eq (perm_verdict r) deny) (Eq (perm_verdict r) ask)) (Eq (perm_verdict r) allow)) ((perm_conflict r s) → (Eq (decided_by r s) (stricter_of (perm_verdict r) (perm_verdict s)))))

-- [NPL-18] 不擅自降级
--   原文：path_blocked(p) → (path_stopped(p) ∧ ¬path_switched(p))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_NPL_18 (p : U) : ((path_blocked p) → (And (path_stopped p) (Not (path_switched p))))
