/-
  自动生成：py/lean_sketch.py（勿手改）｜书：nameplate-registry｜公式 18 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）；本册整册仍 fallback（2 条公式定不了类型）。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  混排：6 条公式出真类型（其中 1 条经 id→content coercion），其符号住 `Coerced` 命名空间；其余公式仍走旧译法（U 侧同名符号不混排）。
  本册 coercion 1 次；用过转换的公式：NPL-18。
  本册降级 1 处（只计仍走旧译法的公式，逐条注释在公理上方）：
    · NPL-01：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）

  骨架零件（旧译法侧，只保类型，不表达语义）：
    U : Type｜Mem Subset : U → U → Prop｜uNum Pair boolOf uBool｜uAdd…uGt
-/

set_option autoImplicit false

-- ── 骨架零件（旧译法侧）────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom Pair : U → U → U

-- ── 旧译法符号表（U 侧）───────────────────────────────────
axiom Registry : U
axiom audit.run : U → Prop
axiom canon : U → U
axiom catalog_immutable : U → Prop
axiom catalog_read : U → Prop
axiom catalog_versioned : U → Prop
axiom coexist : U → U → Prop
axiom decided_by : U → U → U
axiom dup : U → U → Prop
axiom gate : U → U
axiom human : U → U → Prop
axiom in_catalog : U → Prop
axiom merge : U → U → Prop
axiom needs_human : U → Prop
axiom nil : U
axiom parseable : U → Prop
axiom perm_conflict : U → U → Prop
axiom perm_verdict : U → U
axiom plate_of : U → U
axiom prov : U → U
axiom sig : U → U
axiom spec : U → U
axiom stored : U → Prop
axiom stricter_of : U → U → U
axiom suspect : U → U → Prop
axiom tide.process : U

-- ── 真类型零件（core/law/sorts.toml）──────────────────────
axiom SClaim : Type
axiom SContent : Type
axiom SId : Type
axiom coerce_id_content : SId → SContent
noncomputable instance : Coe SId SContent := ⟨coerce_id_content⟩

-- ── 真类型符号（Coerced 命名空间，与 U 侧隔离）─────────────
namespace Coerced
axiom auto : SContent → Prop
axiom canon : SContent → SContent
axiom coexist : SId → SId → Prop
axiom dup : SId → SId → Prop
axiom gate : SContent → SClaim
axiom needs_human : SId → Prop
axiom none : SClaim
axiom parseable : SContent → Prop
axiom path_blocked : SId → Prop
axiom path_stopped : SContent → Prop
axiom path_switched : SId → Prop
axiom sig : SId → Prod SContent SContent
axiom spec : SId → SContent
end Coerced

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [NPL-01] 铭牌三格
--   原文：plate_of(i) = (sig(i), spec(i), prov(i))
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
axiom F_NPL_01 (i : U) : (Eq (plate_of i) (Pair (sig i) (Pair (spec i) (prov i))))

-- [NPL-02] 机械判重（真类型）
--   原文：dup(i, j) ⟺ sig(i) = sig(j) ∧ canon(spec(i)) = canon(spec(j))
axiom F_NPL_02 (i j : SId) : (Iff (Coerced.dup i j) (And (Eq (Coerced.sig i) (Coerced.sig j)) (Eq (Coerced.canon (Coerced.spec i)) (Coerced.canon (Coerced.spec j)))))

-- [NPL-03] 疑似退人
--   原文：suspect(i, j) → human(i, j) ∧ ¬merge(i, j)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_NPL_03 (i j : U) : ((suspect i j) → (And (human i j) (Not (merge i j))))

-- [NPL-04] 合法共存（真类型）
--   原文：sig(i) = sig(j) ∧ spec(i) ≠ spec(j) → coexist(i, j)
axiom F_NPL_04 (i j : SId) : ((And (Eq (Coerced.sig i) (Coerced.sig j)) (Ne (Coerced.spec i) (Coerced.spec j))) → (Coerced.coexist i j))

-- [NPL-05] 三硬规则（真类型）
--   原文：¬parseable(spec(i)) → needs_human(i) ∧ ¬auto(spec(i))
axiom F_NPL_05 (i : SId) : ((Not (Coerced.parseable (Coerced.spec i))) → (And (Coerced.needs_human i) (Not (Coerced.auto (Coerced.spec i)))))

-- [NPL-06] 双钩
--   原文：dedup = gate(reg) ∧ audit.run(tide.process)
axiom F_NPL_06 (dedup reg : U) : (And (Eq dedup (gate reg)) (audit.run tide.process))

-- [NPL-07] 疑似
--   原文：suspect(i, j) ⟺ sig(i) = sig(j) ∧ ¬dup(i, j)
axiom F_NPL_07 (i j : U) : (Iff (suspect i j) (And (Eq (sig i) (sig j)) (Not (dup i j))))

-- [NPL-08] 可共存
--   原文：coexist(i, j) ⟺ ¬dup(i, j)
axiom F_NPL_08 (i j : U) : (Iff (coexist i j) (Not (dup i j)))

-- [NPL-09] 合并即判重
--   原文：merge(i, j) ⟺ dup(i, j)
axiom F_NPL_09 (i j : U) : (Iff (merge i j) (dup i j))

-- [NPL-10] 人裁
--   原文：human(i, j) ⟺ needs_human(i) ∨ needs_human(j)
axiom F_NPL_10 (i j : U) : (Iff (human i j) (Or (needs_human i) (needs_human j)))

-- [NPL-11] 可解析
--   原文：parseable(x) ⟺ canon(x) ≠ nil
axiom F_NPL_11 (x : U) : (Iff (parseable x) (Ne (canon x) nil))

-- [NPL-12] 可自动（真类型）
--   原文：auto(s) ⟺ parseable(s) ∧ gate(s) ≠ none
axiom F_NPL_12 (s : SContent) : (Iff (Coerced.auto s) (And (Coerced.parseable s) (Ne (Coerced.gate s) Coerced.none)))

-- [NPL-13] 退人（真类型）
--   原文：needs_human(i) ⟺ ¬auto(spec(i))
axiom F_NPL_13 (i : SId) : (Iff (Coerced.needs_human i) (Not (Coerced.auto (Coerced.spec i))))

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
axiom F_NPL_17 (r deny ask allow s : U) : (And (Or (Or (Eq (perm_verdict r) deny) (Eq (perm_verdict r) ask)) (Eq (perm_verdict r) allow)) ((perm_conflict r s) → (Eq (decided_by r s) (stricter_of (perm_verdict r) (perm_verdict s)))))

-- [NPL-18] 不擅自降级（真类型，经 coercion）
--   原文：path_blocked(p) → (path_stopped(p) ∧ ¬path_switched(p))
--   注：coercion id→content（path_stopped 的实参）
axiom F_NPL_18 (p : SId) : ((Coerced.path_blocked p) → (And (Coerced.path_stopped p) (Not (Coerced.path_switched p))))
