/-
  自动生成：py/lean_sketch.py（勿手改）｜书：blobstore｜公式 5 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SContent SError SId SState : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom SContent : Type
axiom SError : Type
axiom SId : Type
axiom SState : Type

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom artifact_written : SContent → Prop
axiom blob_stored : SId → SContent → Prop
axiom blob_written : SContent → Prop
axiom bytes_of : SId → Nat
axiom collected : SId → Prop
axiom get : SId → SContent
axiom put : SContent → SId
axiom reason_of : SId → SError
axiom referenced : SId → Prop
axiom refs_checked_of : SId → Nat
axiom reject : SState → Prop
axiom unchanged : SState → Prop
axiom write_at : SId → SContent → SState

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [BLOB-01] 往返恒等
--   原文：∀ b . get(put(b)) = b
axiom F_BLOB_01 : (∀ b : SContent, (Eq (get (put b)) b))

-- [BLOB-02] 内容寻址
--   原文：∀ b1 . ∀ b2 . (put(b1) = put(b2) ⟺ b1 = b2)
axiom F_BLOB_02 : (∀ b1 : SContent, (∀ b2 : SContent, (Iff (Eq (put b1) (put b2)) (Eq b1 b2))))

-- [BLOB-03] 不可变（重复写幂等，异内容拒）
--   原文：∀ i . ∀ b . ∀ c . (blob_stored(i, b) ∧ c = b → unchanged(write_at(i, c))) ∧ (blob_stored(i, b) ∧ c ≠ b → reject(write_at(i, c)))
axiom F_BLOB_03 : (∀ i : SId, (∀ b : SContent, (∀ c : SContent, (And ((And (blob_stored i b) (Eq c b)) → (unchanged (write_at i c))) ((And (blob_stored i b) (Ne c b)) → (reject (write_at i c)))))))

-- [BLOB-04] 回收可审
--   原文：∀ i . collected(i) → (¬referenced(i) ∧ ∃ r . r ∈ GC ∧ r = (i, bytes_of(i), reason_of(i), refs_checked_of(i)))
axiom F_BLOB_04 (GC : List (Prod SId (Prod Nat (Prod SError Nat)))) : (∀ i : SId, ((collected i) → (And (Not (referenced i)) (∃ r : Prod SId (Prod Nat (Prod SError Nat)), (And (r ∈ GC) (Eq r (Prod.mk i (Prod.mk (bytes_of i) (Prod.mk (reason_of i) (refs_checked_of i))))))))))

-- [BLOB-05] 单一写径（artifact 写入必过 blobstore）
--   原文：∀ a . artifact_written(a) → ∃ b . blob_written(b) ∧ a = b
axiom F_BLOB_05 : (∀ a : SContent, ((artifact_written a) → (∃ b : SContent, (And (blob_written b) (Eq a b)))))
