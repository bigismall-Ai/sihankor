/-
  自动生成：py/lean_sketch.py（勿手改）｜书：context｜公式 29 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）；本册整册仍 fallback（2 条公式定不了类型）。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  混排：7 条公式出真类型（其中 4 条经 id→content coercion），其符号住 `Coerced` 命名空间；其余公式仍走旧译法（U 侧同名符号不混排）。
  本册 coercion 6 次；用过转换的公式：CTX-02、CTX-22、CTX-24、CTX-27。
  本册降级 11 处（只计仍走旧译法的公式，逐条注释在公理上方）：
    · CTX-07：算子 `∪` 在论域上不可见，译作桩 `uUnion`（只保元数）
    · CTX-11：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
    · CTX-12：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
    · CTX-14：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · CTX-16：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · CTX-16：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
    · CTX-19：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
    · CTX-25：量词 `∀ s ∈ …` 的论域约束略去（论域统一 U）
    · CTX-26：量词 `∀ d ∈ …` 的论域约束略去（论域统一 U）
    · CTX-26：量词 `∀ q ∈ …` 的论域约束略去（论域统一 U）
    · CTX-26：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）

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
axiom uUnion : U → U → U
axiom uLe : U → U → Prop
axiom uGt : U → U → Prop

-- ── 旧译法符号表（U 侧）───────────────────────────────────
axiom L : U
axiom arg : U → U
axiom assemble : U → U
axiom budget : U → U
axiom canonical : U → U
axiom changed : U → U → Prop
axiom cost : U → U
axiom covers : U → U → Prop
axiom ctx : U → U → U
axiom ctx.refs : U → U
axiom ctx_tokens : U → U
axiom ctx_version : U → U → U
axiom declared : U → Prop
axiom declared_slot : U → Prop
axiom declared_unknown : U → Prop
axiom decompose : U → Prop
axiom dropped : U → U → Prop
axiom entries : U → U
axiom ev : U → U → U
axiom evidence_req : U → U
axiom falsified : U → Prop
axiom final : U → Prop
axiom handoff : U → U → U → Prop
axiom hash : U → U
axiom hits : U → U → Prop
axiom inlined : U → Prop
axiom intent : U → U → U
axiom kind_of : U → U
axiom labeled : U → Prop
axiom locator : U → Prop
axiom logged : U → Prop
axiom logged_span : U → U → U → Prop
axiom missing : U → U
axiom original : U → U
axiom payload : U → U → U
axiom payload_hash : U → U → U
axiom pointer : U → Prop
axiom producer : U → U
axiom read : U → U
axiom read_span : U → U → U → Prop
axiom recorded : U → U → U → Prop
axiom ref : U → U
axiom resolvable : U → Prop
axiom u_section : U → U → U  -- 原 section
axiom sections : U → U → U
axiom selected : U → U → Prop
axiom serves : U → U → Prop
axiom shared : U → U → U
axiom slot_of : U → U
axiom spent : U → U → U
axiom stable_prefix : U → U → U
axiom stale : U → Prop
axiom subtasks : U → U
axiom summary : U → Prop
axiom tokens : U → U
axiom tool_output : U → Prop
axiom unit_budget : U → U
axiom untrusted : U → Prop
axiom verifier : U → U
axiom volatile : U → Prop
axiom why : U → U

-- ── 真类型零件（core/law/sorts.toml）──────────────────────
axiom SClaim : Type
axiom SContent : Type
axiom SId : Type
axiom coerce_id_content : SId → SContent
noncomputable instance : Coe SId SContent := ⟨coerce_id_content⟩

-- ── 真类型符号（Coerced 命名空间，与 U 侧隔离）─────────────
namespace Coerced
axiom appears : SContent → SContent → Prop
axiom budget : SContent → Nat
axiom checkpoint : SContent → Nat → Prop
axiom cold_face : SId → Nat → List SContent
axiom ctx : SId → Nat → List SContent
axiom ctx_tokens : List SContent → Nat
axiom declared : List SContent → Prop
axiom divisible : Nat → Nat → Prop
axiom handoff : SId → SId → Nat → Prop
axiom u_inline : SId → SContent → Prop  -- 原 inline
axiom kind_of : SContent → List SContent
axiom lossless_ok : SContent → Prop
axiom lossless_tried : SId → Prop
axiom u_match : List SClaim → SContent → Prop  -- 原 match
axiom query : List SClaim → Nat → Prop
axiom rejected : SContent → SContent → Prop
axiom render : SId → SContent
axiom resolvable : List SClaim → Prop
axiom selected : SContent → Nat → Prop
axiom shared : SId → SId → List SContent
axiom size : List SContent → Nat
axiom summarized : SContent → Prop
axiom text : SContent → SContent
axiom turn_no : SId → Nat → Nat
end Coerced

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [CTX-01] 上下文分节装配
--   原文：ctx(a, t) = assemble(sections(a, t))
axiom F_CTX_01 (a t : U) : (Eq (ctx a t) (assemble (sections a t)))

-- [CTX-02] 预算不越（预算住章程）（真类型，经 coercion）
--   原文：ctx_tokens(ctx(a, t)) ≤ budget(a)
--   注：coercion id→content（budget 的实参）
axiom F_CTX_02 (a : SId) (t : Nat) : ((Coerced.ctx_tokens (Coerced.ctx a t)) ≤ (Coerced.budget a))

-- [CTX-03] 丢弃留痕
--   原文：dropped(s, t) → logged(s)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_03 (s t : U) : ((dropped s t) → (logged s))

-- [CTX-04] 上下文钉版（规范形）
--   原文：ctx_version(a, t) = hash(canonical(ctx(a, t)))
axiom F_CTX_04 (a t : U) : (Eq (ctx_version a t) (hash (canonical (ctx a t))))

-- [CTX-05] 入选有据（回指可解）（真类型）
--   原文：selected(s, t) → ∃ q . query(q, t) ∧ resolvable(q) ∧ match(q, s)
axiom F_CTX_05 (s : SContent) (t : Nat) : ((Coerced.selected s t) → (∃ q : List SClaim, (And (And (Coerced.query q t) (Coerced.resolvable q)) (Coerced.u_match q s))))

-- [CTX-06] 摘要保引用
--   原文：summary(x) → ctx.refs(x) ⊆ ctx.refs(original(x))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_06 (x : U) : ((summary x) → (Subset (ctx.refs x) (ctx.refs (original x))))

-- [CTX-07] 交接不扩权
--   原文：handoff(a, b, t) → ctx(b, t) ⊆ (ctx(a, t) ∪ shared(a, b))
--   注：算子 `∪` 在论域上不可见，译作桩 `uUnion`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_07 (a b t : U) : ((handoff a b t) → (Subset (ctx b t) (uUnion (ctx a t) (shared a b))))

-- [CTX-08] 分解要覆盖
--   原文：decompose(x) → covers(subtasks(x), x)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_08 (x : U) : ((decompose x) → (covers (subtasks x) x))

-- [CTX-09] 工具输出不可信（须独立复核）
--   原文：tool_output(z) → untrusted(z) ∧ verifier(z) ≠ producer(z)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_09 (z : U) : ((tool_output z) → (And (untrusted z) (Ne (verifier z) (producer z))))

-- [CTX-10] 花费可复算
--   原文：spent(a, t) = cost(ctx(a, t))
axiom F_CTX_10 (a t : U) : (Eq (spent a t) (cost (ctx a t)))

-- [CTX-11] 装配服务意图
--   原文：selected(s, t) → ∃ i . intent(i, t) ∧ serves(s, i)
--   注：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_11 (s t : U) : ((selected s t) → (∃ i : U, (And (uBool (intent i t)) (serves s i))))

-- [CTX-12] 陈旧传播
--   原文：stale(ctx(a, t)) ⟺ ∃ s . section(s, ctx(a, t)) ∧ changed(s, t)
--   注：`section` 是 Lean 先占名，译作 `u_section`
--   注：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
axiom F_CTX_12 (a t : U) : (Iff (stale (ctx a t)) (∃ s : U, (And (uBool (u_section s (ctx a t))) (changed s t))))

-- [CTX-13] 交接声明显式（真类型）
--   原文：handoff(a, b, t) → declared(shared(a, b))
axiom F_CTX_13 (a b : SId) (t : Nat) : ((Coerced.handoff a b t) → (Coerced.declared (Coerced.shared a b)))

-- [CTX-14] 预算双面
--   原文：ctx_tokens(ctx(a, t)) ≤ budget(a) ∧ declared(budget(a))
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_CTX_14 (a t : U) : (And (uLe (ctx_tokens (ctx a t)) (budget a)) (declared (budget a)))

-- [CTX-15] 小节必有已声明种类（真类型）
--   原文：selected(s, t) → declared(kind_of(s))
axiom F_CTX_15 (s : SContent) (t : Nat) : ((Coerced.selected s t) → (Coerced.declared (Coerced.kind_of s)))

-- [CTX-16] 单元预算与指针
--   原文：(inlined(s) → tokens(s) ≤ unit_budget(kind_of(s))) ∧ (tokens(s) > unit_budget(kind_of(s)) → pointer(s) ∧ resolvable(ref(s)))
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
--   注：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
axiom F_CTX_16 (s : U) : (And ((inlined s) → (uLe (tokens s) (unit_budget (kind_of s)))) ((uGt (tokens s) (unit_budget (kind_of s))) → (And (pointer s) (resolvable (ref s)))))

-- [CTX-17] 所见即所哈希
--   原文：payload_hash(a, t) = hash(payload(a, t)) ∧ recorded(a, t, payload_hash(a, t))
axiom F_CTX_17 (a t : U) : (And (Eq (payload_hash a t) (hash (payload a t))) (recorded a t (payload_hash a t)))

-- [CTX-18] 取数覆盖
--   原文：final(a) → (∀ c . c ∈ evidence_req(a) → ev(read(a), c) = pass) ∨ declared_unknown(a)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_18 (a pass : U) : ((final a) → (Or (∀ c : U, ((Mem c (evidence_req a)) → (Eq (ev (read a) c) pass))) (declared_unknown a)))

-- [CTX-19] 不足必留清单
--   原文：declared_unknown(a) → ∃ e . e ∈ L ∧ arg(e) = (a, missing(a)) ∧ ∀ d . (d ∈ missing(a) ⟺ (d ∈ evidence_req(a) ∧ ev(read(a), d) ≠ pass))
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_19 (a pass : U) : ((declared_unknown a) → (∃ e : U, (And (And (Mem e L) (Eq (arg e) (Pair a (missing a)))) (∀ d : U, (Iff (Mem d (missing a)) (And (Mem d (evidence_req a)) (Ne (ev (read a) d) pass)))))))

-- [CTX-20] 定位有据
--   原文：locator(a) → ∀ e . e ∈ entries(a) → ∃ q . q ∈ evidence_req(a) ∧ hits(e, q)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_20 (a : U) : ((locator a) → (∀ e : U, ((Mem e (entries a)) → (∃ q : U, (And (Mem q (evidence_req a)) (hits e q))))))

-- [CTX-21] 读数留段
--   原文：read_span(a, f, span) → logged_span(a, f, span)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_21 (a f span : U) : ((read_span a f span) → (logged_span a f span))

-- [CTX-22] 装配即送达（真类型，经 coercion）
--   原文：(inline(a, s) ∧ declared(kind_of(s)) → appears(render(a), text(s))) ∧ (inline(a, s) ∧ ¬declared(kind_of(s)) → rejected(a, s))
--   注：coercion id→content（rejected 的实参）
axiom F_CTX_22 (a : SId) (s : SContent) : (And ((And (Coerced.u_inline a s) (Coerced.declared (Coerced.kind_of s))) → (Coerced.appears (Coerced.render a) (Coerced.text s))) ((And (Coerced.u_inline a s) (Not (Coerced.declared (Coerced.kind_of s)))) → (Coerced.rejected a s)))

-- [CTX-23] 凡逐出必标类
--   原文：dropped(s, t) → labeled(s) ∧ why(s) ∈ W
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_23 (s t W : U) : ((dropped s t) → (And (labeled s) (Mem (why s) W)))

-- [CTX-23-full] 证伪才许逐出（pure_law）
--   原文：dropped(s, t) → falsified(s) ∧ why(s) ∈ W
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_23_full (s t W : U) : ((dropped s t) → (And (falsified s) (Mem (why s) W)))

-- [CTX-24] 冷面回读检查点（真类型，经 coercion）
--   原文：size(cold_face(a, t)) > 0 ∧ divisible(turn_no(a, t), N) → checkpoint(a, t)
--   注：coercion id→content（checkpoint 的实参）
axiom F_CTX_24 (a : SId) (t N : Nat) : ((And ((Coerced.size (Coerced.cold_face a t)) > 0) (Coerced.divisible (Coerced.turn_no a t) N)) → (Coerced.checkpoint a t))

-- [CTX-25] 稳定前缀无易变件
--   原文：∀ s ∈ ctx(a,t) . (volatile(s) → s ∉ stable_prefix(a,t))
--   注：量词 `∀ s ∈ …` 的论域约束略去（论域统一 U）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_25 (a t : U) : (∀ s : U, ((volatile s) → (Not (Mem s (stable_prefix a t)))))

-- [CTX-26] 动态面近生成点
--   原文：∀ d ∈ ctx(a,t) . (volatile(d) → ∀ q ∈ ctx(a,t) . (¬volatile(q) → slot_of(q) ≤ slot_of(d)))
--   注：量词 `∀ d ∈ …` 的论域约束略去（论域统一 U）
--   注：量词 `∀ q ∈ …` 的论域约束略去（论域统一 U）
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_26 : (∀ d : U, ((volatile d) → (∀ q : U, ((Not (volatile q)) → (uLe (slot_of q) (slot_of d))))))

-- [CTX-27] 无损先于有损（真类型，经 coercion）
--   原文：ctx_tokens(ctx(a,t)) > budget(a) → (lossless_tried(a) ∧ (lossless_ok(a) → ¬summarized(a)))
--   注：coercion id→content（budget 的实参）
--   注：coercion id→content（lossless_ok 的实参）
--   注：coercion id→content（summarized 的实参）
axiom F_CTX_27 (a : SId) (t : Nat) : (((Coerced.ctx_tokens (Coerced.ctx a t)) > (Coerced.budget a)) → (And (Coerced.lossless_tried a) ((Coerced.lossless_ok a) → (Not (Coerced.summarized a)))))

-- [CTX-28] 注入槽位声明
--   原文：selected(s,t) → (declared_slot(s) ∧ slot_of(s) ∈ slots)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_CTX_28 (s t slots : U) : ((selected s t) → (And (declared_slot s) (Mem (slot_of s) slots)))
