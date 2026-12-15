/-
  自动生成：py/lean_sketch.py（勿手改）｜书：retrieval｜公式 8 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）；本册整册仍 fallback（4 条公式定不了类型）。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  混排：1 条公式出真类型（其中 0 条经 id→content coercion），其符号住 `Coerced` 命名空间；其余公式仍走旧译法（U 侧同名符号不混排）。
  本册 coercion 0 次（没有引用被取值的公式）。
  本册降级 9 处（只计仍走旧译法的公式，逐条注释在公理上方）：
    · RET-01：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
    · RET-04：量词 `∀ h1 ∈ …` 的论域约束略去（论域统一 U）
    · RET-04：量词 `∀ h2 ∈ …` 的论域约束略去（论域统一 U）
    · RET-04：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
    · RET-04：算子 `<` 在论域上不可见，译作桩 `uLt`（只保元数）
    · RET-05：算子 `<` 在论域上不可见，译作桩 `uLt`（只保元数）
    · RET-06：量词 `∀ h1 ∈ …` 的论域约束略去（论域统一 U）
    · RET-06：量词 `∀ h2 ∈ …` 的论域约束略去（论域统一 U）
    · RET-08：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）

  骨架零件（旧译法侧，只保类型，不表达语义）：
    U : Type｜Mem Subset : U → U → Prop｜uNum Pair boolOf uBool｜uAdd…uGt
-/

set_option autoImplicit false

-- ── 骨架零件（旧译法侧）────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom Pair : U → U → U
axiom uBool : U → Prop
axiom uLt : U → U → Prop
axiom uGt : U → U → Prop

-- ── 旧译法符号表（U 侧）───────────────────────────────────
axiom before : U → U → Prop
axiom canon_query : U → U
axiom count : U → U
axiom declared : U → Prop
axiom declared_effect : U → U
axiom declared_risk : U → U
axiom dropped : U → U → Prop
axiom file : U → U
axiom file_sha : U → U
axiom hand_edited : U → Prop
axiom hash : U → U
axiom hit : U → U → Prop
axiom idempotent : U → Prop
axiom in_repo : U → Prop
axiom line_span : U → U
axiom logged : U → Prop
axiom u_match : U → U → Prop  -- 原 match
axiom order_key : U → U
axiom out : U → U
axiom path : U → U
axiom project : U → Prop
axiom recorded : U → U → U → Prop
axiom rel : U → U
axiom render : U → U
axiom retrieval : U → Prop
axiom returned : U → U → Prop
axiom sha : U → U
axiom shape : U → U
axiom sorted : U → Prop
axiom text : U → U
axiom total : U → U
axiom truncated : U → Prop
axiom unit : U → U

-- ── 真类型零件（core/law/sorts.toml）──────────────────────
axiom SContent : Type

-- ── 真类型符号（Coerced 命名空间，与 U 侧隔离）─────────────
namespace Coerced
axiom canon_query : SContent → SContent
axiom declared : SContent → Prop
axiom fallback : SContent → SContent
axiom matchable : SContent → Prop
axiom query_form : SContent → SContent
end Coerced

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [RET-01] 检索单元闭形
--   原文：unit(h) = (path(h), line_span(h), file_sha(h), sha(h)) ∧ sha(h) = hash(text(unit(h))) ∧ file_sha(h) = hash(file(h))
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
axiom F_RET_01 (h : U) : (And (And (Eq (unit h) (Pair (path h) (Pair (line_span h) (Pair (file_sha h) (sha h))))) (Eq (sha h) (hash (text (unit h))))) (Eq (file_sha h) (hash (file h))))

-- [RET-02] 查询规范形幂等（真类型）
--   原文：canon_query(canon_query(q)) = canon_query(q) ∧ query_form(q) ∈ query_forms ∧ (¬matchable(q) → declared(fallback(q)))
axiom F_RET_02 (q : SContent) (query_forms : List SContent) : (And (And (Eq (Coerced.canon_query (Coerced.canon_query q)) (Coerced.canon_query q)) ((Coerced.query_form q) ∈ query_forms)) ((Not (Coerced.matchable q)) → (Coerced.declared (Coerced.fallback q))))

-- [RET-03] 命中须回指
--   原文：hit(h, q) → match(canon_query(q), text(unit(h))) ∧ recorded(a, t, sha(h))
--   注：`match` 是 Lean 先占名，译作 `u_match`
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_RET_03 (h q a t : U) : ((hit h q) → (And (u_match (canon_query q) (text (unit h))) (recorded a t (sha h))))

-- [RET-04] 排序确定
--   原文：sorted(H) ∧ (∀ h1 ∈ H . ∀ h2 ∈ H . (rel(h1) > rel(h2) → before(h1, h2)) ∧ (rel(h1) = rel(h2) ∧ h1 ≠ h2 → (before(h1, h2) ⟺ order_key(h1) < order_key(h2))))
--   注：量词 `∀ h1 ∈ …` 的论域约束略去（论域统一 U）
--   注：量词 `∀ h2 ∈ …` 的论域约束略去（论域统一 U）
--   注：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
--   注：算子 `<` 在论域上不可见，译作桩 `uLt`（只保元数）
axiom F_RET_04 (H : U) : (And (sorted H) (∀ h1 : U, (∀ h2 : U, (And ((uGt (rel h1) (rel h2)) → (before h1 h2)) ((And (Eq (rel h1) (rel h2)) (Ne h1 h2)) → (Iff (before h1 h2) (uLt (order_key h1) (order_key h2))))))))

-- [RET-05] 工具截断留痕
--   原文：returned(H, q) → (declared(total(q)) ∧ (count(H) < total(q) → (truncated(H) ∧ dropped(H, q) ∧ logged(H))))
--   注：算子 `<` 在论域上不可见，译作桩 `uLt`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_RET_05 (H q : U) : ((returned H q) → (And (declared (total q)) ((uLt (count H) (total q)) → (And (And (truncated H) (dropped H q)) (logged H)))))

-- [RET-06] 单元唯一
--   原文：returned(H, q) → (∀ h1 ∈ H . ∀ h2 ∈ H . (unit(h1) = unit(h2) → h1 = h2))
--   注：量词 `∀ h1 ∈ …` 的论域约束略去（论域统一 U）
--   注：量词 `∀ h2 ∈ …` 的论域约束略去（论域统一 U）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_RET_06 (H q : U) : ((returned H q) → (∀ h1 : U, (∀ h2 : U, ((Eq (unit h1) (unit h2)) → (Eq h1 h2)))))

-- [RET-07] 索引可重渲
--   原文：project(index) ∧ idempotent(index) ∧ ¬in_repo(index) ∧ (hand_edited(out(index)) → hash(out(index)) ≠ hash(render(index)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_RET_07 (index : U) : (And (And (And (project index) (idempotent index)) (Not (in_repo index))) ((hand_edited (out index)) → (Ne (hash (out index)) (hash (render index)))))

-- [RET-08] 五口同形
--   原文：(∃ d . retrieval(d)) ∧ (∀ d . retrieval(d) → shape(out(d)) = envelope) ∧ (∀ d . retrieval(d) → (declared_effect(d) ∧ declared_risk(d)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
--   注：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
axiom F_RET_08 (envelope : U) : (And (And (∃ d : U, (retrieval d)) (∀ d : U, ((retrieval d) → (Eq (shape (out d)) envelope)))) (∀ d : U, ((retrieval d) → (And (uBool (declared_effect d)) (uBool (declared_risk d))))))
