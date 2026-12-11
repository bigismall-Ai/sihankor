/-
  自动生成：py/lean_sketch.py（勿手改）｜书：agent-runtime｜公式 44 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）；本册整册仍 fallback（1 条公式定不了类型）。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  混排：14 条公式出真类型（其中 8 条经 id→content coercion），其符号住 `Coerced` 命名空间；其余公式仍走旧译法（U 侧同名符号不混排）。
  本册 coercion 12 次；用过转换的公式：AGT-02、AGT-06、AGT-10、AGT-11、AGT-16、AGT-30、AGT-31、AGT-36。
  本册降级 10 处（只计仍走旧译法的公式，逐条注释在公理上方）：
    · AGT-07：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · AGT-14：算子 `+` 在论域上不可见，译作桩 `uAdd`（只保元数）
    · AGT-03：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
    · AGT-20：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
    · AGT-37：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · AGT-37：算子 `+` 在论域上不可见，译作桩 `uAdd`（只保元数）
    · AGT-39：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · AGT-40：算子 `/` 在论域上不可见，译作桩 `uDiv`（只保元数）
    · AGT-40：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · AGT-45：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）

  骨架零件（旧译法侧，只保类型，不表达语义）：
    U : Type｜Mem Subset : U → U → Prop｜uNum Pair boolOf uBool｜uAdd…uGt
-/

set_option autoImplicit false

-- ── 骨架零件（旧译法侧）────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom Pair : U → U → U
axiom uAdd : U → U → U
axiom uDiv : U → U → U
axiom uLe : U → U → Prop
axiom uGe : U → U → Prop

-- ── 旧译法符号表（U 侧）───────────────────────────────────
axiom L : U
axiom active : U → U
axiom advanced : U → U → Prop
axiom agt.idle : U
axiom agt.removed : U
axiom agt.running : U
axiom artifact_kind : U → U
axiom artifact_types : U
axiom call_in_turn : U → U → Prop
axiom call_state : U → U
axiom calls_in_turn : U → U → U
axiom cancelled : U → Prop
axiom charter : U → U
axiom check : U → U
axiom child : U → U → Prop
axiom close_after : U → U
axiom completed : U → Prop
axiom ctx : U → U → U
axiom ctx_tokens : U → U
axiom ctx_version : U → U → U
axiom decidable : U → Prop
axiom decision.conflict : U → U → Prop
axiom decision.redundant : U → U → Prop
axiom decision.subsumes : U → U → Prop
axiom defined : U → Prop
axiom delegate : U → U → Prop
axiom deliverable : U → U
axiom effects : U → U
axiom ev : U → U → U
axiom finalized : U → Prop
axiom handwritten : U → Prop
axiom hash : U → U
axiom idempotent : U → Prop
axiom impls : U → U
axiom intent.C : U
axiom intent.envelope : U → U
axiom intent.state : U → U
axiom invoked : U → U → Prop
axiom is_deliverable : U → Prop
axiom judged : U → U
axiom ledger_ok : U → Prop
axiom ledger_refs : U → U
axiom legal_edge : U → U → Prop
axiom limit : U → U
axiom llm_judge : U → Prop
axiom max_calls : U → U
axiom max_turns : U → U
axiom min_ratio : U → U
axiom moved : U → U → U → Prop
axiom next_state : U → U
axiom none : U
axiom nudge_after : U → U
axiom nudged : U → Prop
axiom nudged_window : U → Prop
axiom u_open : U → U  -- 原 open
axiom out : U → U
axiom output : U → U
axiom pass : U
axiom precondition : U → U
axiom project : U → Prop
axiom push_tool : U → Prop
axiom rec_pair : U → U
axiom rec_triple : U → U
axiom refs : U → U
axiom registered : U → Prop
axiom render : U → U
axiom repair : U → Prop
axiom requirement : U → Prop
axiom responded_tokens : U → U → U
axiom result_in_turn : U → U → Prop
axiom same_precondition : U → U → Prop
axiom same_result_count : U → U
axiom same_scope : U → U → Prop
axiom score : U → U
axiom sign_policy : U → U
axiom sign_policy_set : U
axiom silent : U → Prop
axiom spent : U → U → U
axiom start : U → Prop
axiom task_of : U → U
axiom tools : U → U
axiom total : U → U
axiom traced : U → Prop
axiom transition : U → U → U → Prop
axiom turn_at : U → U → Prop
axiom turns : U → U
axiom verifiers : U → U
axiom wo : U → U
axiom wo.accept : U → U
axiom wo.batches : U → U
axiom wo.failed : U → Prop
axiom wo.hash : U → U
axiom wo.provenance : U → Prop
axiom wo.sealed : U → Prop
axiom wo.sealed_hash : U → U
axiom wo.snap : U → U

-- ── 真类型零件（core/law/sorts.toml）──────────────────────
axiom SContent : Type
axiom SId : Type
axiom SRef : Type
axiom SState : Type
axiom coerce_id_content : SId → SContent
noncomputable instance : Coe SId SContent := ⟨coerce_id_content⟩

-- ── 真类型符号（Coerced 命名空间，与 U 侧隔离）─────────────
namespace Coerced
axiom L : List SContent
axiom advanced : SContent → Nat → Prop
axiom agt.idle : SState
axiom agt.removed : SState
axiom agt.running : SState
axiom artifact_types : List SId
axiom budget : SContent → Nat
axiom canon : SContent → SContent
axiom canon_tuple : Prod SContent (Prod SContent SContent) → SContent
axiom committed : SId → Prop
axiom count : List SId → Nat
axiom ctx : SId → Nat → List SContent
axiom ctx_recorded : SId → Nat → Prop
axiom ctx_ref : List SContent → SRef
axiom declared : SContent → Prop
axiom declared_effect : SContent → SContent
axiom declared_risk : SContent → SContent
axiom effect : SId → Prop
axiom epoch : SId → SContent
axiom gate_bound : SId → Prop
axiom hash : SContent → SContent
axiom human_signed : SId → Prop
axiom impls : SId → List SId
axiom in_exec_face : SContent → Prop
axiom invoked : SId → SId → Prop
axiom last_progress : SId → Nat → Nat
axiom lock : SContent → SContent
axiom member : SContent → Prop
axiom mentioned : SContent → Prop
axiom must_review : SContent → Prop
axiom must_review_cmd : SContent → Prop
axiom object_state : {α : Type} → α → SState
axiom pending_sign : SContent → Prop
axiom plate_at : SContent → SContent → Prod SContent SContent
axiom plate_sha : SContent → SContent
axiom plate_table : SId → SContent
axiom rec_pair : SContent → Prod SId SId
axiom registered : SContent → Prop
axiom report : SContent → SContent
axiom resolvable : SRef → Prop
axiom review_gate : SId → SId
axiom sealed : SContent → Prop
axiom sess : SContent → SId
axiom signed : SId → SContent → Prop
axiom signed_tree : SContent → SContent
axiom spent : SId → Nat → Nat
axiom stall_threshold : SId → Nat
axiom stalled : SId → Nat → Nat → Prop
axiom subj : SContent → SContent
axiom summed : SContent → SContent → Prop
axiom tree : SContent → SContent
axiom verifiers : SId → List SId
end Coerced

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [AGT-01] 代理必有章程
--   原文：start(a) → registered(charter(a))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_01 (a : U) : ((start a) → (registered (charter a)))

-- [AGT-02] 工具必在铭牌（真类型，经 coercion）
--   原文：invoked(a, d) → registered(d)
--   注：coercion id→content（registered 的实参）
axiom F_AGT_02 (a d : SId) : ((Coerced.invoked a d) → (Coerced.registered d))

-- [AGT-04] 上下文钉版
--   原文：turn_at(a, t) → registered(ctx_version(a, t))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_04 (a t : U) : ((turn_at a t) → (registered (ctx_version a t)))

-- [AGT-05] 委派不扩权
--   原文：delegate(a, b) → tools(b) ⊆ tools(a)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_05 (a b : U) : ((delegate a b) → (Subset (tools b) (tools a)))

-- [AGT-06] 预算不可越（真类型，经 coercion）
--   原文：spent(a, t) ≤ budget(a)
--   注：coercion id→content（budget 的实参）
axiom F_AGT_06 (a : SId) (t : Nat) : ((Coerced.spent a t) ≤ (Coerced.budget a))

-- [AGT-07] 轮数有上限
--   原文：turns(a) ≤ max_turns(a)
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_AGT_07 (a : U) : (uLe (turns a) (max_turns a))

-- [AGT-08] 取消必传播
--   原文：cancelled(p) → ∀ c . child(c, p) → cancelled(c)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_08 (p : U) : ((cancelled p) → (∀ c : U, ((child c p) → (cancelled c))))

-- [AGT-10] 副作用须人签（真类型，经 coercion）
--   原文：effect(d) ∧ invoked(a, d) → ∃ s . signed(s, d)
--   注：coercion id→content（signed 的实参）
axiom F_AGT_10 (d a : SId) : ((And (Coerced.effect d) (Coerced.invoked a d)) → (∃ s : SId, (Coerced.signed s d)))

-- [AGT-11] 提交绑树（真类型，经 coercion）
--   原文：committed(c) → tree(c) = signed_tree(c)
--   注：coercion id→content（tree 的实参）
--   注：coercion id→content（signed_tree 的实参）
axiom F_AGT_11 (c : SId) : ((Coerced.committed c) → (Eq (Coerced.tree c) (Coerced.signed_tree c)))

-- [AGT-12] 不推远程
--   原文：¬∃ p . push_tool(p)
axiom F_AGT_12 : (Not (∃ p : U, (push_tool p)))

-- [AGT-13] 上下文只记引用（真类型）
--   原文：ctx_recorded(a, t) → resolvable(ctx_ref(ctx(a, t)))
axiom F_AGT_13 (a : SId) (t : Nat) : ((Coerced.ctx_recorded a t) → (Coerced.resolvable (Coerced.ctx_ref (Coerced.ctx a t))))

-- [AGT-14] 花费按上下文复算
--   原文：spent(a, t) = ctx_tokens(ctx(a, t)) + responded_tokens(a, t)
--   注：算子 `+` 在论域上不可见，译作桩 `uAdd`（只保元数）
axiom F_AGT_14 (a t : U) : (Eq (spent a t) (uAdd (ctx_tokens (ctx a t)) (responded_tokens a t)))

-- [AGT-03] 每步必入账
--   原文：invoked(a, d) → ∃ e . e ∈ L ∧ rec_pair(e) = (a, d)
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_03 (a d : U) : ((invoked a d) → (∃ e : U, (And (Mem e L) (Eq (rec_pair e) (Pair a d)))))

-- [AGT-15] 执行面自述（真类型）
--   原文：(sealed(e) ⟺ (declared(declared_effect(e)) ∧ declared(declared_risk(e)) ∧ (declared_effect(e), declared_risk(e)) = plate_at(epoch(sess(e)), subj(e)) ∧ plate_sha(e) = hash(canon_tuple((subj(e), declared_effect(e), declared_risk(e)))))) ∧ (invoked(a, d) → ∃ x . x ∈ L ∧ rec_pair(x) = (a, d) ∧ sealed(x))
axiom F_AGT_15 (e : SContent) (a d : SId) : (And (Iff (Coerced.sealed e) (And (And (And (Coerced.declared (Coerced.declared_effect e)) (Coerced.declared (Coerced.declared_risk e))) (Eq (Prod.mk (Coerced.declared_effect e) (Coerced.declared_risk e)) (Coerced.plate_at (Coerced.epoch (Coerced.sess e)) (Coerced.subj e)))) (Eq (Coerced.plate_sha e) (Coerced.hash (Coerced.canon_tuple (Prod.mk (Coerced.subj e) (Prod.mk (Coerced.declared_effect e) (Coerced.declared_risk e)))))))) ((Coerced.invoked a d) → (∃ x : SContent, (And (And (x ∈ Coerced.L) (Eq (Coerced.rec_pair x) (Prod.mk a d))) (Coerced.sealed x)))))

-- [AGT-16] 纪元分表（真类型，经 coercion）
--   原文：epoch(s) = hash(canon(plate_table(s))) ∧ hash(canon(lock(epoch(s)))) = epoch(s) ∧ (epoch(s1) ≠ epoch(s2) → ¬summed(report(s1), report(s2)))
--   注：coercion id→content（report 的实参）
--   注：coercion id→content（report 的实参）
axiom F_AGT_16 (s s1 s2 : SId) : (And (And (Eq (Coerced.epoch s) (Coerced.hash (Coerced.canon (Coerced.plate_table s)))) (Eq (Coerced.hash (Coerced.canon (Coerced.lock (Coerced.epoch s)))) (Coerced.epoch s))) ((Ne (Coerced.epoch s1) (Coerced.epoch s2)) → (Not (Coerced.summed (Coerced.report s1) (Coerced.report s2)))))

-- [AGT-17] 工单闭集
--   原文：start(s) → ∃ h . wo(s) = wo.snap(intent.envelope(h)) ∧ intent.state(h) = intent.C ∧ (∃ k . k ∈ wo.accept(h)) ∧ (∀ c . c ∈ wo.accept(h) → wo.provenance(c)) ∧ wo.sealed(wo(s))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_17 (s : U) : ((start s) → (∃ h : U, (And (And (And (And (Eq (wo s) (wo.snap (intent.envelope h))) (Eq (intent.state h) intent.C)) (∃ k : U, (Mem k (wo.accept h)))) (∀ c : U, ((Mem c (wo.accept h)) → (wo.provenance c)))) (wo.sealed (wo s)))))

-- [AGT-18] 封口即冻结
--   原文：∀ b . b ∈ wo.batches(s) → wo.hash(wo(s)) = wo.sealed_hash(open(s))
--   注：`open` 是 Lean 先占名，译作 `u_open`
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_18 (s : U) : (∀ b : U, ((Mem b (wo.batches s)) → (Eq (wo.hash (wo s)) (wo.sealed_hash (u_open s)))))

-- [AGT-19] 验收即心跳
--   原文：completed(s) → ∃ c . c ∈ wo.accept(wo(s)) ∧ ev(refs(c), deliverable(s)) = pass
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_19 (s : U) : ((completed s) → (∃ c : U, (And (Mem c (wo.accept (wo s))) (Eq (ev (refs c) (deliverable s)) pass))))

-- [AGT-20] 失败留证
--   原文：wo.failed(b) → ∃ e . e ∈ ledger_refs(L) ∧ rec_triple(e) = (b, c, output(b))
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_20 (b c : U) : ((wo.failed b) → (∃ e : U, (And (Mem e (ledger_refs L)) (Eq (rec_triple e) (Pair b (Pair c (output b)))))))

-- [AGT-21] 闲置零消耗（真类型）
--   原文：object_state(a) = agt.idle → ∀ d . ¬invoked(a, d)
axiom F_AGT_21 (a : SId) : ((Eq (Coerced.object_state a) Coerced.agt.idle) → (∀ d : SId, (Not (Coerced.invoked a d))))

-- [AGT-22] 提及即唤醒（真类型）
--   原文：mentioned(a) → object_state(a) ≠ agt.idle
axiom F_AGT_22 (a : SContent) : ((Coerced.mentioned a) → (Ne (Coerced.object_state a) Coerced.agt.idle))

-- [AGT-23] 团队静默判据
--   原文：silent(t) ⟺ ∀ m . ¬advanced(m, t)
axiom F_AGT_23 (t : U) : (Iff (silent t) (∀ m : U, (Not (advanced m t))))

-- [AGT-24] 静默且未完成才催
--   原文：silent(t) → (nudged_window(t) ⟺ ¬completed(task_of(t)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_24 (t : U) : ((silent t) → (Iff (nudged_window t) (Not (completed (task_of t)))))

-- [AGT-25] 成员态闭集（真类型）
--   原文：member(m) → (object_state(m) = agt.running ∨ object_state(m) = agt.idle ∨ object_state(m) = agt.removed)
axiom F_AGT_25 (m : SContent) : ((Coerced.member m) → (Or (Or (Eq (Coerced.object_state m) Coerced.agt.running) (Eq (Coerced.object_state m) Coerced.agt.idle)) (Eq (Coerced.object_state m) Coerced.agt.removed)))

-- [AGT-26] 终态不可复活
--   原文：¬moved(m, agt.removed, agt.running) ∧ ¬moved(m, agt.removed, agt.idle)
axiom F_AGT_26 (m : U) : (And (Not (moved m agt.removed agt.running)) (Not (moved m agt.removed agt.idle)))

-- [AGT-27] 验证者配比（真类型）
--   原文：count(impls(w)) ≥ impl_min ∧ count(impls(w)) ≤ impl_max ∧ (∃ v . v ∈ verifiers(w))
axiom F_AGT_27 (w : SId) (impl_min impl_max : Nat) : (And (And ((Coerced.count (Coerced.impls w)) ≥ impl_min) ((Coerced.count (Coerced.impls w)) ≤ impl_max)) (∃ v : SId, (v ∈ (Coerced.verifiers w))))

-- [AGT-28] 验证者不兼任
--   原文：∀ v . v ∈ verifiers(w) → v ∉ impls(w)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_28 (w : U) : (∀ v : U, ((Mem v (verifiers w)) → (Not (Mem v (impls w)))))

-- [AGT-29] 产物类型闭集
--   原文：∀ s . is_deliverable(s) → artifact_kind(s) ∈ artifact_types
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_29 : (∀ s : U, ((is_deliverable s) → (Mem (artifact_kind s) artifact_types)))

-- [AGT-30] 类型—审阅门绑定（真类型，经 coercion）
--   原文：∀ t . t ∈ artifact_types → (gate_bound(t) ∧ (must_review(t) ∧ ¬human_signed(review_gate(t)) → ¬in_exec_face(t)))
--   注：coercion id→content（must_review 的实参）
--   注：coercion id→content（in_exec_face 的实参）
axiom F_AGT_30 : (∀ t : SId, ((t ∈ Coerced.artifact_types) → (And (Coerced.gate_bound t) ((And (Coerced.must_review t) (Not (Coerced.human_signed (Coerced.review_gate t)))) → (Not (Coerced.in_exec_face t))))))

-- [AGT-31] 命令级人签覆盖（真类型，经 coercion）
--   原文：∀ d . ∀ a . (invoked(a, d) ∧ must_review_cmd(d)) → pending_sign(d)
--   注：coercion id→content（must_review_cmd 的实参）
--   注：coercion id→content（pending_sign 的实参）
axiom F_AGT_31 : (∀ d : SId, (∀ a : SId, ((And (Coerced.invoked a d) (Coerced.must_review_cmd d)) → (Coerced.pending_sign d))))

-- [AGT-32] 人签策略取值闭集
--   原文：∀ s . sign_policy(s) ∈ sign_policy_set
axiom F_AGT_32 : (∀ s : U, (Mem (sign_policy s) sign_policy_set))

-- [AGT-33] 要求—检查一一绑定
--   原文：∀ r . requirement(r) → (check(r) ≠ none ∧ decidable(check(r)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_33 : (∀ r : U, ((requirement r) → (And (Ne (check r) none) (decidable (check r)))))

-- [AGT-34] 检查必为机械判据
--   原文：∀ r . ∀ c . (requirement(r) ∧ check(r) = c) → ¬llm_judge(c)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_34 : (∀ r : U, (∀ c : U, ((And (requirement r) (Eq (check r) c)) → (Not (llm_judge c)))))

-- [AGT-35] 轮次原子与修复留痕
--   原文：(∀ t . ∀ c . call_in_turn(t, c) → result_in_turn(t, c)) ∧ (∀ r . repair(r) → traced(r))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_35 : (And (∀ t : U, (∀ c : U, ((call_in_turn t c) → (result_in_turn t c)))) (∀ r : U, ((repair r) → (traced r))))

-- [AGT-36] 停滞判据（真类型，经 coercion）
--   原文：∀ m . ∀ t . ∀ k . stalled(m, t, k) ⟺ ((k - last_progress(m, t)) > stall_threshold(m) ∧ ¬advanced(m, t))
--   注：coercion id→content（advanced 的实参）
axiom F_AGT_36 : (∀ m : SId, (∀ t : Nat, (∀ k : Nat, (Iff (Coerced.stalled m t k) (And ((k - (Coerced.last_progress m t)) > (Coerced.stall_threshold m)) (Not (Coerced.advanced m t)))))))

-- [AGT-37] 不收敛强制收口
--   原文：∀ w . same_result_count(w) ≥ nudge_after(w) → (nudged(w) ∧ (same_result_count(w) ≥ nudge_after(w) + close_after(w) → finalized(w)))
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
--   注：算子 `+` 在论域上不可见，译作桩 `uAdd`（只保元数）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_37 : (∀ w : U, ((uGe (same_result_count w) (nudge_after w)) → (And (nudged w) ((uGe (same_result_count w) (uAdd (nudge_after w) (close_after w))) → (finalized w)))))

-- [AGT-38] 调用状态闭集与合法转移
--   原文：∀ c . call_state(c) ∈ call_state_set ∧ (transition(c, call_state(c), next_state(c)) → legal_edge(call_state(c), next_state(c)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_38 (call_state_set : U) : (∀ c : U, (And (Mem (call_state c) call_state_set) ((transition c (call_state c) (next_state c)) → (legal_edge (call_state c) (next_state c)))))

-- [AGT-39] 一轮多调用上限
--   原文：∀ a . ∀ t . calls_in_turn(a, t) ≤ max_calls(a)
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_AGT_39 : (∀ a : U, (∀ t : U, (uLe (calls_in_turn a t) (max_calls a))))

-- [AGT-40] 判卷分数定义域
--   原文：defined(score(b_id)) ⟺ (ledger_ok(b_id) ∧ judged(b_id) / total(b_content) ≥ min_ratio(b_id))
--   注：算子 `/` 在论域上不可见，译作桩 `uDiv`（只保元数）
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
axiom F_AGT_40 (b_id b_content : U) : (Iff (defined (score b_id)) (And (ledger_ok b_id) (uGe (uDiv (judged b_id) (total b_content)) (min_ratio b_id))))

-- [AGT-42] 决策冲突
--   原文：decision.conflict(d1,d2) ⟺ same_scope(d1,d2) ∧ same_precondition(d1,d2) ∧ effects(d1) ≠ effects(d2)
axiom F_AGT_42 (d1 d2 : U) : (Iff (decision.conflict d1 d2) (And (And (same_scope d1 d2) (same_precondition d1 d2)) (Ne (effects d1) (effects d2))))

-- [AGT-43] 决策双向包含冗余
--   原文：decision.redundant(d1,d2) ⟺ decision.subsumes(d1,d2) ∧ decision.subsumes(d2,d1)
axiom F_AGT_43 (d1 d2 : U) : (Iff (decision.redundant d1 d2) (And (decision.subsumes d1 d2) (decision.subsumes d2 d1)))

-- [AGT-44] 决策收纳
--   原文：decision.subsumes(d1,d2) ⟺ same_scope(d1,d2) ∧ precondition(d2) ⊆ precondition(d1) ∧ effects(d1) ⊆ effects(d2)
axiom F_AGT_44 (d1 d2 : U) : (Iff (decision.subsumes d1 d2) (And (And (same_scope d1 d2) (Subset (precondition d2) (precondition d1))) (Subset (effects d1) (effects d2))))

-- [AGT-45] 并发硬上限
--   原文：active(l) ≤ limit(l)
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_AGT_45 (l : U) : (uLe (active l) (limit l))

-- [AGT-46] 手册投影可复算
--   原文：∀ r . project(r) → (idempotent(r) ∧ (handwritten(out(r)) → hash(out(r)) ≠ hash(render(r))))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_46 : (∀ r : U, ((project r) → (And (idempotent r) ((handwritten (out r)) → (Ne (hash (out r)) (hash (render r)))))))
