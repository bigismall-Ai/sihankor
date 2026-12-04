/-
  自动生成：py/lean_sketch.py（勿手改）｜书：context｜公式 29 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。
  本册 coercion 8 次（id→content，引用被取值）；用过转换的公式：CTX-02、CTX-14、CTX-22、CTX-24、CTX-27。

  类型层零件（真类型，不是桩）：
    SClaim SContent SEvidence SId SRef SVerdict : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom SEvidence : Type
axiom SId : Type
axiom SRef : Type
axiom SVerdict : Type
axiom coerce_id_content : SId → SContent
noncomputable instance : Coe SId SContent := ⟨coerce_id_content⟩

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom L : List SContent
axiom appears : SContent → SContent → Prop
axiom arg : SContent → Prod SId (List SClaim)
axiom assemble : List SContent → List SContent
axiom budget : SContent → Nat
axiom canonical : List SContent → SContent
axiom changed : SContent → Nat → Prop
axiom checkpoint : SContent → Nat → Prop
axiom cold_face : SId → Nat → List SContent
axiom context_slots_closed : List Nat
axiom cost : List SContent → Nat
axiom covers : List SId → SId → Prop
axiom ctx : SId → Nat → List SContent
axiom ctx.refs : SContent → List SContent
axiom ctx_tokens : List SContent → Nat
axiom ctx_version : SId → Nat → SContent
axiom declared : {α : Type} → α → Prop
axiom declared_slot : SContent → Prop
axiom declared_unknown : SId → Prop
axiom decompose : SId → Prop
axiom divisible : Nat → Nat → Prop
axiom dropped : SContent → Nat → Prop
axiom dropped_why_closed : List SContent
axiom entries : SId → List SEvidence
axiom ev : List SEvidence → SClaim → SVerdict
axiom evidence_req : SId → List SClaim
axiom falsified : SContent → Prop
axiom final : SId → Prop
axiom handoff : SId → SId → Nat → Prop
axiom hash : SContent → SContent
axiom hits : SEvidence → SClaim → Prop
axiom u_inline : SId → SContent → Prop  -- 原 inline
axiom inlined : SContent → Prop
axiom intent : SId → Nat → Prop
axiom kind_of : SContent → SId
axiom labeled : SContent → Prop
axiom locator : SId → Prop
axiom logged : SContent → Prop
axiom logged_span : SContent → SContent → SContent → Prop
axiom lossless_ok : SContent → Prop
axiom lossless_tried : SId → Prop
axiom u_match : List SClaim → SContent → Prop  -- 原 match
axiom missing : SId → List SClaim
axiom original : SContent → SContent
axiom payload : SId → Nat → SContent
axiom payload_hash : SId → Nat → SContent
axiom pointer : SContent → Prop
axiom producer : SEvidence → SId
axiom query : List SClaim → Nat → Prop
axiom read : SId → List SEvidence
axiom read_span : SContent → SContent → SContent → Prop
axiom recorded : SId → Nat → SContent → Prop
axiom ref : SContent → SRef
axiom rejected : SContent → SContent → Prop
axiom render : SId → SContent
axiom resolvable : {α : Type} → α → Prop
axiom u_section : SContent → List SContent → Prop  -- 原 section
axiom sections : SId → Nat → List SContent
axiom selected : SContent → Nat → Prop
axiom serves : SContent → SId → Prop
axiom shared : SId → SId → List SContent
axiom size : List SContent → Nat
axiom slot_of : SContent → Nat
axiom spent : SId → Nat → Nat
axiom stable_prefix : SId → Nat → List SContent
axiom stale : List SContent → Prop
axiom subtasks : SId → List SId
axiom summarized : SContent → Prop
axiom summary : SContent → Prop
axiom text : SContent → SContent
axiom tokens : SContent → Nat
axiom tool_output : SEvidence → Prop
axiom turn_no : SId → Nat → Nat
axiom unit_budget : SId → Nat
axiom untrusted : SEvidence → Prop
axiom verifier : SEvidence → SId
axiom volatile : SContent → Prop
axiom why : SContent → SContent

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [CTX-01] 上下文分节装配
--   原文：ctx(a, t) = assemble(sections(a, t))
axiom F_CTX_01 (a : SId) (t : Nat) : (Eq (ctx a t) (assemble (sections a t)))

-- [CTX-02] 预算不越（预算住章程）
--   原文：ctx_tokens(ctx(a, t)) ≤ budget(a)
axiom F_CTX_02 (a : SId) (t : Nat) : ((ctx_tokens (ctx a t)) ≤ (budget a))

-- [CTX-03] 丢弃留痕
--   原文：dropped(s, t) → logged(s)
axiom F_CTX_03 (s : SContent) (t : Nat) : ((dropped s t) → (logged s))

-- [CTX-04] 上下文钉版（规范形）
--   原文：ctx_version(a, t) = hash(canonical(ctx(a, t)))
axiom F_CTX_04 (a : SId) (t : Nat) : (Eq (ctx_version a t) (hash (canonical (ctx a t))))

-- [CTX-05] 入选有据（回指可解）
--   原文：selected(s, t) → ∃ q . query(q, t) ∧ resolvable(q) ∧ match(q, s)
axiom F_CTX_05 (s : SContent) (t : Nat) : ((selected s t) → (∃ q : List SClaim, (And (And (query q t) (resolvable q)) (u_match q s))))

-- [CTX-06] 摘要保引用
--   原文：summary(x) → ctx.refs(x) ⊆ ctx.refs(original(x))
axiom F_CTX_06 (x : SContent) : ((summary x) → (∀ sub1 : SContent, (sub1 ∈ (ctx.refs x) → sub1 ∈ (ctx.refs (original x)))))

-- [CTX-07] 交接不扩权
--   原文：handoff(a, b, t) → ctx(b, t) ⊆ (ctx(a, t) ∪ shared(a, b))
axiom F_CTX_07 (a b : SId) (t : Nat) : ((handoff a b t) → (∀ sub1 : SContent, (sub1 ∈ (ctx b t) → sub1 ∈ ((ctx a t) ++ (shared a b)))))

-- [CTX-08] 分解要覆盖
--   原文：decompose(x) → covers(subtasks(x), x)
axiom F_CTX_08 (x : SId) : ((decompose x) → (covers (subtasks x) x))

-- [CTX-09] 工具输出不可信（须独立复核）
--   原文：tool_output(z) → untrusted(z) ∧ verifier(z) ≠ producer(z)
axiom F_CTX_09 (z : SEvidence) : ((tool_output z) → (And (untrusted z) (Ne (verifier z) (producer z))))

-- [CTX-10] 花费可复算
--   原文：spent(a, t) = cost(ctx(a, t))
axiom F_CTX_10 (a : SId) (t : Nat) : (Eq (spent a t) (cost (ctx a t)))

-- [CTX-11] 装配服务意图
--   原文：selected(s, t) → ∃ i . intent(i, t) ∧ serves(s, i)
axiom F_CTX_11 (s : SContent) (t : Nat) : ((selected s t) → (∃ i : SId, (And (intent i t) (serves s i))))

-- [CTX-12] 陈旧传播
--   原文：stale(ctx(a, t)) ⟺ ∃ s . section(s, ctx(a, t)) ∧ changed(s, t)
axiom F_CTX_12 (a : SId) (t : Nat) : (Iff (stale (ctx a t)) (∃ s : SContent, (And (u_section s (ctx a t)) (changed s t))))

-- [CTX-13] 交接声明显式
--   原文：handoff(a, b, t) → declared(shared(a, b))
axiom F_CTX_13 (a b : SId) (t : Nat) : ((handoff a b t) → (declared (shared a b)))

-- [CTX-14] 预算双面
--   原文：ctx_tokens(ctx(a, t)) ≤ budget(a) ∧ declared(budget(a))
axiom F_CTX_14 (a : SId) (t : Nat) : (And ((ctx_tokens (ctx a t)) ≤ (budget a)) (declared (budget a)))

-- [CTX-15] 小节必有已声明种类
--   原文：selected(s, t) → declared(kind_of(s))
axiom F_CTX_15 (s : SContent) (t : Nat) : ((selected s t) → (declared (kind_of s)))

-- [CTX-16] 单元预算与指针
--   原文：(inlined(s) → tokens(s) ≤ unit_budget(kind_of(s))) ∧ (tokens(s) > unit_budget(kind_of(s)) → pointer(s) ∧ resolvable(ref(s)))
axiom F_CTX_16 (s : SContent) : (And ((inlined s) → ((tokens s) ≤ (unit_budget (kind_of s)))) (((tokens s) > (unit_budget (kind_of s))) → (And (pointer s) (resolvable (ref s)))))

-- [CTX-17] 所见即所哈希
--   原文：payload_hash(a, t) = hash(payload(a, t)) ∧ recorded(a, t, payload_hash(a, t))
axiom F_CTX_17 (a : SId) (t : Nat) : (And (Eq (payload_hash a t) (hash (payload a t))) (recorded a t (payload_hash a t)))

-- [CTX-18] 取数覆盖
--   原文：final(a) → (∀ c . c ∈ evidence_req(a) → ev(read(a), c) = pass) ∨ declared_unknown(a)
axiom F_CTX_18 (a : SId) (pass : SVerdict) : ((final a) → (Or (∀ c : SClaim, ((c ∈ (evidence_req a)) → (Eq (ev (read a) c) pass))) (declared_unknown a)))

-- [CTX-19] 不足必留清单
--   原文：declared_unknown(a) → ∃ e . e ∈ L ∧ arg(e) = (a, missing(a)) ∧ ∀ d . (d ∈ missing(a) ⟺ (d ∈ evidence_req(a) ∧ ev(read(a), d) ≠ pass))
axiom F_CTX_19 (a : SId) (pass : SVerdict) : ((declared_unknown a) → (∃ e : SContent, (And (And (e ∈ L) (Eq (arg e) (Prod.mk a (missing a)))) (∀ d : SClaim, (Iff (d ∈ (missing a)) (And (d ∈ (evidence_req a)) (Ne (ev (read a) d) pass)))))))

-- [CTX-20] 定位有据
--   原文：locator(a) → ∀ e . e ∈ entries(a) → ∃ q . q ∈ evidence_req(a) ∧ hits(e, q)
axiom F_CTX_20 (a : SId) : ((locator a) → (∀ e : SEvidence, ((e ∈ (entries a)) → (∃ q : SClaim, (And (q ∈ (evidence_req a)) (hits e q))))))

-- [CTX-21] 读数留段
--   原文：read_span(a, f, span) → logged_span(a, f, span)
axiom F_CTX_21 (a f span : SContent) : ((read_span a f span) → (logged_span a f span))

-- [CTX-22] 装配即送达
--   原文：(inline(a, s) ∧ declared(kind_of(s)) → appears(render(a), text(s))) ∧ (inline(a, s) ∧ ¬declared(kind_of(s)) → rejected(a, s))
axiom F_CTX_22 (a : SId) (s : SContent) : (And ((And (u_inline a s) (declared (kind_of s))) → (appears (render a) (text s))) ((And (u_inline a s) (Not (declared (kind_of s)))) → (rejected a s)))

-- [CTX-23] 凡逐出必标类
--   原文：dropped(s, t) → labeled(s) ∧ why(s) ∈ dropped_why_closed
axiom F_CTX_23 (s : SContent) (t : Nat) : ((dropped s t) → (And (labeled s) ((why s) ∈ dropped_why_closed)))

-- [CTX-23-full] 证伪才许逐出（pure_law）
--   原文：dropped(s, t) → falsified(s) ∧ why(s) ∈ dropped_why_closed
axiom F_CTX_23_full (s : SContent) (t : Nat) : ((dropped s t) → (And (falsified s) ((why s) ∈ dropped_why_closed)))

-- [CTX-24] 冷面回读检查点
--   原文：size(cold_face(a, t)) > 0 ∧ divisible(turn_no(a, t), N) → checkpoint(a, t)
axiom F_CTX_24 (a : SId) (t N : Nat) : ((And ((size (cold_face a t)) > 0) (divisible (turn_no a t) N)) → (checkpoint a t))

-- [CTX-25] 稳定前缀无易变件
--   原文：∀ s ∈ ctx(a,t) . (volatile(s) → s ∉ stable_prefix(a,t))
axiom F_CTX_25 (a : SId) (t : Nat) : (∀ s : SContent, (s ∈ (ctx a t) → ((volatile s) → (¬ (s ∈ (stable_prefix a t))))))

-- [CTX-26] 动态面近生成点
--   原文：∀ d ∈ ctx(a,t) . (volatile(d) → ∀ q ∈ ctx(a,t) . (¬volatile(q) → slot_of(q) ≤ slot_of(d)))
axiom F_CTX_26 (a : SId) (t : Nat) : (∀ d : SContent, (d ∈ (ctx a t) → ((volatile d) → (∀ q : SContent, (q ∈ (ctx a t) → ((Not (volatile q)) → ((slot_of q) ≤ (slot_of d))))))))

-- [CTX-27] 无损先于有损
--   原文：ctx_tokens(ctx(a,t)) > budget(a) → (lossless_tried(a) ∧ (lossless_ok(a) → ¬summarized(a)))
axiom F_CTX_27 (a : SId) (t : Nat) : (((ctx_tokens (ctx a t)) > (budget a)) → (And (lossless_tried a) ((lossless_ok a) → (Not (summarized a)))))

-- [CTX-28] 注入槽位声明
--   原文：selected(s,t) → (declared_slot(s) ∧ slot_of(s) ∈ context_slots_closed)
axiom F_CTX_28 (s : SContent) (t : Nat) : ((selected s t) → (And (declared_slot s) ((slot_of s) ∈ context_slots_closed)))
