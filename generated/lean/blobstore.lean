/-
  自动生成：py/lean_sketch.py（勿手改）｜书：blobstore｜公式 5 条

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
    · BLOB-04：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom Pair : U → U → U

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom artifact_written : U → Prop
axiom blob_stored : U → U → Prop
axiom blob_written : U → Prop
axiom bytes_of : U → U
axiom collected : U → Prop
axiom get : U → U
axiom put : U → U
axiom reason_of : U → U
axiom referenced : U → Prop
axiom refs_checked_of : U → U
axiom reject : U → Prop
axiom unchanged : U → Prop
axiom write_at : U → U → U

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [BLOB-01] 往返恒等
--   原文：∀ b . get(put(b)) = b
axiom F_BLOB_01 : (∀ b : U, (Eq (get (put b)) b))

-- [BLOB-02] 内容寻址
--   原文：∀ b1 . ∀ b2 . (put(b1) = put(b2) ⟺ b1 = b2)
axiom F_BLOB_02 : (∀ b1 : U, (∀ b2 : U, (Iff (Eq (put b1) (put b2)) (Eq b1 b2))))

-- [BLOB-03] 不可变（重复写幂等，异内容拒）
--   原文：∀ i . ∀ b . ∀ c . (blob_stored(i, b) ∧ c = b → unchanged(write_at(i, c))) ∧ (blob_stored(i, b) ∧ c ≠ b → reject(write_at(i, c)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_BLOB_03 : (∀ i : U, (∀ b : U, (∀ c : U, (And ((And (blob_stored i b) (Eq c b)) → (unchanged (write_at i c))) ((And (blob_stored i b) (Ne c b)) → (reject (write_at i c)))))))

-- [BLOB-04] 回收可审
--   原文：∀ i . collected(i) → (¬referenced(i) ∧ ∃ r . r ∈ GC ∧ r = (i, bytes_of(i), reason_of(i), refs_checked_of(i)))
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_BLOB_04 (GC : U) : (∀ i : U, ((collected i) → (And (Not (referenced i)) (∃ r : U, (And (Mem r GC) (Eq r (Pair i (Pair (bytes_of i) (Pair (reason_of i) (refs_checked_of i))))))))))

-- [BLOB-05] 单一写径（artifact 写入必过 blobstore）
--   原文：∀ a . artifact_written(a) → ∃ b . blob_written(b) ∧ a = b
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_BLOB_05 : (∀ a : U, ((artifact_written a) → (∃ b : U, (And (blob_written b) (Eq a b)))))
