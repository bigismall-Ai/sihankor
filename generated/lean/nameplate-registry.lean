/-
  自动生成：py/lean_sketch.py（勿手改）｜书：nameplate-registry｜公式 18 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。
  本册 coercion 1 次（id→content，引用被取值）；用过转换的公式：NPL-18。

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
axiom coerce_id_content : SId → SContent
noncomputable instance : Coe SId SContent := ⟨coerce_id_content⟩

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom u_Acc : SId → SContent  -- 原 Acc
axiom In : SId → SContent
axiom Out : SId → SContent
axiom Registry : List SId
axiom u_admit : SId → Prop  -- 原 admit
axiom allow : SVerdict
axiom ask : SVerdict
axiom audit.run : SId → Prop
axiom auto : SId → Prop
axiom canon : SContent → SContent
axiom catalog_immutable : SId → Prop
axiom catalog_read : SId → Prop
axiom catalog_versioned : SId → Prop
axiom coexist : SId → SId → Prop
axiom decided_by : SId → SId → SVerdict
axiom deny : SVerdict
axiom dup : SId → SId → Prop
axiom gate : List SClaim → SClaim
axiom human : SId → SId → Prop
axiom id_of : SId → Prod (Prod SContent SContent) SContent
axiom in_catalog : SContent → Prop
axiom merge : SId → SId → Prop
axiom needs_human : SId → Prop
axiom nil : SContent
axiom parseable : SContent → Prop
axiom path_blocked : SId → Prop
axiom path_stopped : SContent → Prop
axiom path_switched : SId → Prop
axiom perm_conflict : SId → SId → Prop
axiom perm_verdict : SId → SVerdict
axiom plate_of : SId → Prod (Prod SContent SContent) (Prod SContent SContent)
axiom prov : SId → SContent
axiom register : SId → Prop
axiom sig : SId → Prod SContent SContent
axiom spec : SId → SContent
axiom stored : SId → Prop
axiom stricter_of : SVerdict → SVerdict → SVerdict
axiom suspect : SId → SId → Prop
axiom tide.process : SId

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [NPL-01] 铭牌三格
--   原文：plate_of(i) = (sig(i), spec(i), prov(i))
axiom F_NPL_01 (i : SId) : (Eq (plate_of i) (Prod.mk (sig i) (Prod.mk (spec i) (prov i))))

-- [NPL-02] 机械判重
--   原文：dup(i, j) ⟺ admit(i) ∧ admit(j) ∧ id_of(i) = id_of(j)
axiom F_NPL_02 (i j : SId) : (Iff (dup i j) (And (And (u_admit i) (u_admit j)) (Eq (id_of i) (id_of j))))

-- [NPL-03] 疑似退人
--   原文：suspect(i, j) → human(i, j) ∧ ¬merge(i, j)
axiom F_NPL_03 (i j : SId) : ((suspect i j) → (And (human i j) (Not (merge i j))))

-- [NPL-04] 合法共存
--   原文：admit(i) ∧ admit(j) ∧ In(i) = In(j) ∧ Out(i) = Out(j) ∧ Acc(i) ≠ Acc(j) → coexist(i, j)
axiom F_NPL_04 (i j : SId) : ((And (And (And (And (u_admit i) (u_admit j)) (Eq (In i) (In j))) (Eq (Out i) (Out j))) (Ne (u_Acc i) (u_Acc j))) → (coexist i j))

-- [NPL-05] 三硬规则
--   原文：¬admit(i) → ¬register(i) ∧ ¬auto(i)
axiom F_NPL_05 (i : SId) : ((Not (u_admit i)) → (And (Not (register i)) (Not (auto i))))

-- [NPL-06] 双钩
--   原文：dedup = gate(reg) ∧ audit.run(tide.process)
axiom F_NPL_06 (dedup : SClaim) (reg : List SClaim) : (And (Eq dedup (gate reg)) (audit.run tide.process))

-- [NPL-07] 疑似
--   原文：suspect(i, j) ⟺ sig(i) = sig(j) ∧ ¬dup(i, j)
axiom F_NPL_07 (i j : SId) : (Iff (suspect i j) (And (Eq (sig i) (sig j)) (Not (dup i j))))

-- [NPL-08] 可共存
--   原文：coexist(i, j) ⟺ admit(i) ∧ admit(j) ∧ ¬dup(i, j)
axiom F_NPL_08 (i j : SId) : (Iff (coexist i j) (And (And (u_admit i) (u_admit j)) (Not (dup i j))))

-- [NPL-09] 合并即判重
--   原文：merge(i, j) ⟺ dup(i, j)
axiom F_NPL_09 (i j : SId) : (Iff (merge i j) (dup i j))

-- [NPL-10] 人裁
--   原文：human(i, j) ⟺ ¬admit(i) ∨ ¬admit(j)
axiom F_NPL_10 (i j : SId) : (Iff (human i j) (Or (Not (u_admit i)) (Not (u_admit j))))

-- [NPL-11] 可解析
--   原文：parseable(x) ⟺ canon(x) ≠ nil
axiom F_NPL_11 (x : SContent) : (Iff (parseable x) (Ne (canon x) nil))

-- [NPL-12] 可自动
--   原文：auto(i) ⟺ admit(i)
axiom F_NPL_12 (i : SId) : (Iff (auto i) (u_admit i))

-- [NPL-13] 未进册退人
--   原文：needs_human(i) ⟺ ¬admit(i)
axiom F_NPL_13 (i : SId) : (Iff (needs_human i) (Not (u_admit i)))

-- [NPL-14] 存下来的
--   原文：stored(r) ⟺ r ∈ Registry
axiom F_NPL_14 (r : SId) : (Iff (stored r) (r ∈ Registry))

-- [NPL-15] 未受信必过闸
--   原文：in_catalog(e) → parseable(e)
axiom F_NPL_15 (e : SContent) : ((in_catalog e) → (parseable e))

-- [NPL-16] 目录不可变
--   原文：catalog_read(c) → (catalog_immutable(c) ∧ catalog_versioned(c))
axiom F_NPL_16 (c : SId) : ((catalog_read c) → (And (catalog_immutable c) (catalog_versioned c)))

-- [NPL-17] 权限判定序闭集
--   原文：(perm_verdict(r) = deny ∨ perm_verdict(r) = ask ∨ perm_verdict(r) = allow) ∧ (perm_conflict(r, s) → decided_by(r, s) = stricter_of(perm_verdict(r), perm_verdict(s)))
axiom F_NPL_17 (r s : SId) : (And (Or (Or (Eq (perm_verdict r) deny) (Eq (perm_verdict r) ask)) (Eq (perm_verdict r) allow)) ((perm_conflict r s) → (Eq (decided_by r s) (stricter_of (perm_verdict r) (perm_verdict s)))))

-- [NPL-18] 不擅自降级
--   原文：path_blocked(p) → (path_stopped(p) ∧ ¬path_switched(p))
axiom F_NPL_18 (p : SId) : ((path_blocked p) → (And (path_stopped p) (Not (path_switched p))))
