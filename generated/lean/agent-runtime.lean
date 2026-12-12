/-
  自动生成：py/lean_sketch.py（勿手改）｜书：agent-runtime｜公式 51 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。
  本册 coercion 12 次（id→content，引用被取值）；用过转换的公式：AGT-02、AGT-06、AGT-10、AGT-11、AGT-16、AGT-30、AGT-31、AGT-36。

  类型层零件（真类型，不是桩）：
    SClaim SContent SEvidence SId SRef SState SVerdict : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom SState : Type
axiom SVerdict : Type
axiom coerce_id_content : SId → SContent
noncomputable instance : Coe SId SContent := ⟨coerce_id_content⟩

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom L : List SContent
axiom active : SId → Nat
axiom advanced : SContent → Nat → Prop
axiom agt.idle : SState
axiom agt.removed : SState
axiom agt.running : SState
axiom artifact_kind : SId → SId
axiom artifact_types : List SId
axiom budget : SContent → Nat
axiom call_in_turn : Nat → SId → Prop
axiom call_state : SId → SState
axiom calls_in_turn : SId → Nat → Nat
axiom cancelled : SId → Prop
axiom canon : SContent → SContent
axiom canon_tuple : Prod SContent (Prod SContent SContent) → SContent
axiom charter : SId → SContent
axiom check : SContent → SClaim
axiom child : SId → SId → Prop
axiom close_after : SId → Nat
axiom committed : SId → Prop
axiom completed : SId → Prop
axiom count : List SId → Nat
axiom ctx : SId → Nat → List SContent
axiom ctx_recorded : SId → Nat → Prop
axiom ctx_ref : List SContent → SRef
axiom ctx_tokens : List SContent → Nat
axiom ctx_version : SId → Nat → SContent
axiom decidable : SClaim → Prop
axiom decision.conflict : SId → SId → Prop
axiom decision.redundant : SId → SId → Prop
axiom decision.subsumes : SId → SId → Prop
axiom declared : SContent → Prop
axiom declared_effect : SContent → SContent
axiom declared_risk : SContent → SContent
axiom defined : Nat → Prop
axiom delegate : SContent → SContent → Prop
axiom deliverable : SId → SClaim
axiom effect : SId → Prop
axiom effects : SId → List SContent
axiom epoch : SId → SContent
axiom ev : List SEvidence → SClaim → SVerdict
axiom finalized : SId → Prop
axiom gate_bound : SId → Prop
axiom hand_edited : SContent → Prop
axiom hash : SContent → SContent
axiom human_signed : SId → Prop
axiom idempotent : SId → Prop
axiom impls : SId → List SId
axiom in_exec_face : SContent → Prop
axiom intent.C : SState
axiom intent.envelope : SId → List SClaim
axiom intent.state : SId → SState
axiom invoked : SId → SId → Prop
axiom is_deliverable : SId → Prop
axiom judged : SId → Nat
axiom last_progress : SId → Nat → Nat
axiom ledger_ok : SId → Prop
axiom ledger_refs : List SContent → List SContent
axiom legal_edge : SState → SState → Prop
axiom limit : SId → Nat
axiom llm_judge : SClaim → Prop
axiom lock : SContent → SContent
axiom max_calls : SId → Nat
axiom max_turns : SId → Nat
axiom member : SContent → Prop
axiom mentioned : SContent → Prop
axiom min_ratio : SId → Nat
axiom moved : SContent → SState → SState → Prop
axiom must_review : SContent → Prop
axiom must_review_cmd : SContent → Prop
axiom next_state : SId → SState
axiom none : SClaim
axiom nudge_after : SId → Nat
axiom nudged : SId → Prop
axiom nudged_window : Nat → Prop
axiom object_state : {α : Type} → α → SState
axiom u_open : SId → SContent  -- 原 open
axiom out : SId → SContent
axiom output : SId → SContent
axiom pass : SVerdict
axiom pending_sign : SContent → Prop
axiom plate_at : SContent → SContent → Prod SContent SContent
axiom plate_sha : SContent → SContent
axiom plate_table : SId → SContent
axiom precondition : SId → List SId
axiom project : SId → Prop
axiom push_tool : SContent → Prop
axiom rec_pair : SContent → Prod SId SId
axiom rec_triple : SContent → Prod SId (Prod SContent SContent)
axiom refs : SClaim → List SEvidence
axiom registered : SContent → Prop
axiom render : SId → SContent
axiom repair : SContent → Prop
axiom report : SContent → SContent
axiom requirement : SContent → Prop
axiom resolvable : SRef → Prop
axiom responded_tokens : SId → Nat → Nat
axiom result_in_turn : Nat → SId → Prop
axiom review_gate : SId → SId
axiom same_precondition : SId → SId → Prop
axiom same_result_count : SId → Nat
axiom same_scope : SId → SId → Prop
axiom score : SId → Nat
axiom sealed : SContent → Prop
axiom sess : SContent → SId
axiom sg.absent : SId → SId → Prop
axiom sg.absent_kind : SId → SId
axiom sg.absent_only : SId → Prop
axiom sg.action_of : SId → SId
axiom sg.append_only : SId → Prop
axiom sg.bench_calibrated : Prop
axiom sg.chat_section : SId → Prop
axiom sg.complete : SId → Prop
axiom sg.decision : SId → SId
axiom sg.holds : SId → Prop
axiom sg.loaded : SId → Prop
axiom sg.on_disk : SId → Prop
axiom sg.policy_note : SId → Prop
axiom sg.present : SId → SId → Prop
axiom sg.python_present : SId → Prop
axiom sg.reads_max : SId → Prop
axiom sg.reported : SId → Prop
axiom sg.required : SId → SId → Prop
axiom sg.row_keys : SId → List SId
axiom sg.seat_after : SId → SId
axiom sg.seat_before : SId → SId
axiom sg.shadow : SId → Prop
axiom sg.started : SId → Prop
axiom sg.tower_note : SId → Prop
axiom sign_policy : SId → SId
axiom sign_policy_set : List SId
axiom signed : SId → SContent → Prop
axiom signed_tree : SContent → SContent
axiom silent : Nat → Prop
axiom spent : SId → Nat → Nat
axiom stall_threshold : SId → Nat
axiom stalled : SId → Nat → Nat → Prop
axiom start : SId → Prop
axiom subj : SContent → SContent
axiom summed : SContent → SContent → Prop
axiom task_of : Nat → SId
axiom tools : SContent → List SContent
axiom total : SContent → Nat
axiom traced : SContent → Prop
axiom transition : SId → SState → SState → Prop
axiom tree : SContent → SContent
axiom turn_at : SId → Nat → Prop
axiom turns : SId → Nat
axiom verifiers : SId → List SId
axiom wo : SId → SId
axiom wo.accept : SId → List SClaim
axiom wo.batches : SId → List SContent
axiom wo.failed : SId → Prop
axiom wo.hash : SId → SContent
axiom wo.provenance : SClaim → Prop
axiom wo.sealed : SId → Prop
axiom wo.sealed_hash : SContent → SContent
axiom wo.snap : List SClaim → SId

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [AGT-01] 代理必有章程
--   原文：start(a) → registered(charter(a))
axiom F_AGT_01 (a : SId) : ((start a) → (registered (charter a)))

-- [AGT-02] 工具必在铭牌
--   原文：invoked(a, d) → registered(d)
axiom F_AGT_02 (a d : SId) : ((invoked a d) → (registered d))

-- [AGT-04] 上下文钉版
--   原文：turn_at(a, t) → registered(ctx_version(a, t))
axiom F_AGT_04 (a : SId) (t : Nat) : ((turn_at a t) → (registered (ctx_version a t)))

-- [AGT-05] 委派不扩权
--   原文：delegate(a, b) → tools(b) ⊆ tools(a)
axiom F_AGT_05 (a b : SContent) : ((delegate a b) → (∀ sub1 : SContent, (sub1 ∈ (tools b) → sub1 ∈ (tools a))))

-- [AGT-06] 预算不可越
--   原文：spent(a, t) ≤ budget(a)
axiom F_AGT_06 (a : SId) (t : Nat) : ((spent a t) ≤ (budget a))

-- [AGT-07] 轮数有上限
--   原文：turns(a) ≤ max_turns(a)
axiom F_AGT_07 (a : SId) : ((turns a) ≤ (max_turns a))

-- [AGT-08] 取消必传播
--   原文：cancelled(p) → ∀ c . child(c, p) → cancelled(c)
axiom F_AGT_08 (p : SId) : ((cancelled p) → (∀ c : SId, ((child c p) → (cancelled c))))

-- [AGT-10] 副作用须人签
--   原文：effect(d) ∧ invoked(a, d) → ∃ s . signed(s, d)
axiom F_AGT_10 (d a : SId) : ((And (effect d) (invoked a d)) → (∃ s : SId, (signed s d)))

-- [AGT-11] 提交绑树
--   原文：committed(c) → tree(c) = signed_tree(c)
axiom F_AGT_11 (c : SId) : ((committed c) → (Eq (tree c) (signed_tree c)))

-- [AGT-12] 不推远程
--   原文：¬∃ p . push_tool(p)
axiom F_AGT_12 : (Not (∃ p : SContent, (push_tool p)))

-- [AGT-13] 上下文只记引用
--   原文：ctx_recorded(a, t) → resolvable(ctx_ref(ctx(a, t)))
axiom F_AGT_13 (a : SId) (t : Nat) : ((ctx_recorded a t) → (resolvable (ctx_ref (ctx a t))))

-- [AGT-14] 花费按上下文复算
--   原文：spent(a, t) = ctx_tokens(ctx(a, t)) + responded_tokens(a, t)
axiom F_AGT_14 (a : SId) (t : Nat) : (Eq (spent a t) ((ctx_tokens (ctx a t)) + (responded_tokens a t)))

-- [AGT-03] 每步必入账
--   原文：invoked(a, d) → ∃ e . e ∈ L ∧ rec_pair(e) = (a, d)
axiom F_AGT_03 (a d : SId) : ((invoked a d) → (∃ e : SContent, (And (e ∈ L) (Eq (rec_pair e) (Prod.mk a d)))))

-- [AGT-15] 执行面自述
--   原文：(sealed(e) ⟺ (declared(declared_effect(e)) ∧ declared(declared_risk(e)) ∧ (declared_effect(e), declared_risk(e)) = plate_at(epoch(sess(e)), subj(e)) ∧ plate_sha(e) = hash(canon_tuple((subj(e), declared_effect(e), declared_risk(e)))))) ∧ (invoked(a, d) → ∃ x . x ∈ L ∧ rec_pair(x) = (a, d) ∧ sealed(x))
axiom F_AGT_15 (e : SContent) (a d : SId) : (And (Iff (sealed e) (And (And (And (declared (declared_effect e)) (declared (declared_risk e))) (Eq (Prod.mk (declared_effect e) (declared_risk e)) (plate_at (epoch (sess e)) (subj e)))) (Eq (plate_sha e) (hash (canon_tuple (Prod.mk (subj e) (Prod.mk (declared_effect e) (declared_risk e)))))))) ((invoked a d) → (∃ x : SContent, (And (And (x ∈ L) (Eq (rec_pair x) (Prod.mk a d))) (sealed x)))))

-- [AGT-16] 纪元分表
--   原文：epoch(s) = hash(canon(plate_table(s))) ∧ hash(canon(lock(epoch(s)))) = epoch(s) ∧ (epoch(s1) ≠ epoch(s2) → ¬summed(report(s1), report(s2)))
axiom F_AGT_16 (s s1 s2 : SId) : (And (And (Eq (epoch s) (hash (canon (plate_table s)))) (Eq (hash (canon (lock (epoch s)))) (epoch s))) ((Ne (epoch s1) (epoch s2)) → (Not (summed (report s1) (report s2)))))

-- [AGT-17] 工单闭集
--   原文：start(s) → ∃ h . wo(s) = wo.snap(intent.envelope(h)) ∧ intent.state(h) = intent.C ∧ (∃ k . k ∈ wo.accept(h)) ∧ (∀ c . c ∈ wo.accept(h) → wo.provenance(c)) ∧ wo.sealed(wo(s))
axiom F_AGT_17 (s : SId) : ((start s) → (∃ h : SId, (And (And (And (And (Eq (wo s) (wo.snap (intent.envelope h))) (Eq (intent.state h) intent.C)) (∃ k : SClaim, (k ∈ (wo.accept h)))) (∀ c : SClaim, ((c ∈ (wo.accept h)) → (wo.provenance c)))) (wo.sealed (wo s)))))

-- [AGT-18] 封口即冻结
--   原文：∀ b . b ∈ wo.batches(s) → wo.hash(wo(s)) = wo.sealed_hash(open(s))
axiom F_AGT_18 (s : SId) : (∀ b : SContent, ((b ∈ (wo.batches s)) → (Eq (wo.hash (wo s)) (wo.sealed_hash (u_open s)))))

-- [AGT-19] 验收即心跳
--   原文：completed(s) → ∃ c . c ∈ wo.accept(wo(s)) ∧ ev(refs(c), deliverable(s)) = pass
axiom F_AGT_19 (s : SId) : ((completed s) → (∃ c : SClaim, (And (c ∈ (wo.accept (wo s))) (Eq (ev (refs c) (deliverable s)) pass))))

-- [AGT-20] 失败留证
--   原文：wo.failed(b) → ∃ e . e ∈ ledger_refs(L) ∧ rec_triple(e) = (b, c, output(b))
axiom F_AGT_20 (b : SId) (c : SContent) : ((wo.failed b) → (∃ e : SContent, (And (e ∈ (ledger_refs L)) (Eq (rec_triple e) (Prod.mk b (Prod.mk c (output b)))))))

-- [AGT-21] 闲置零消耗
--   原文：object_state(a) = agt.idle → ∀ d . ¬invoked(a, d)
axiom F_AGT_21 (a : SId) : ((Eq (object_state a) agt.idle) → (∀ d : SId, (Not (invoked a d))))

-- [AGT-22] 提及即唤醒
--   原文：mentioned(a) → object_state(a) ≠ agt.idle
axiom F_AGT_22 (a : SContent) : ((mentioned a) → (Ne (object_state a) agt.idle))

-- [AGT-23] 团队静默判据
--   原文：silent(t) ⟺ ∀ m . ¬advanced(m, t)
axiom F_AGT_23 (t : Nat) : (Iff (silent t) (∀ m : SContent, (Not (advanced m t))))

-- [AGT-24] 静默且未完成才催
--   原文：silent(t) → (nudged_window(t) ⟺ ¬completed(task_of(t)))
axiom F_AGT_24 (t : Nat) : ((silent t) → (Iff (nudged_window t) (Not (completed (task_of t)))))

-- [AGT-25] 成员态闭集
--   原文：member(m) → (object_state(m) = agt.running ∨ object_state(m) = agt.idle ∨ object_state(m) = agt.removed)
axiom F_AGT_25 (m : SContent) : ((member m) → (Or (Or (Eq (object_state m) agt.running) (Eq (object_state m) agt.idle)) (Eq (object_state m) agt.removed)))

-- [AGT-26] 终态不可复活
--   原文：¬moved(m, agt.removed, agt.running) ∧ ¬moved(m, agt.removed, agt.idle)
axiom F_AGT_26 (m : SContent) : (And (Not (moved m agt.removed agt.running)) (Not (moved m agt.removed agt.idle)))

-- [AGT-27] 验证者配比
--   原文：count(impls(w)) ≥ impl_min ∧ count(impls(w)) ≤ impl_max ∧ (∃ v . v ∈ verifiers(w))
axiom F_AGT_27 (w : SId) (impl_min impl_max : Nat) : (And (And ((count (impls w)) ≥ impl_min) ((count (impls w)) ≤ impl_max)) (∃ v : SId, (v ∈ (verifiers w))))

-- [AGT-28] 验证者不兼任
--   原文：∀ v . v ∈ verifiers(w) → v ∉ impls(w)
axiom F_AGT_28 (w : SId) : (∀ v : SId, ((v ∈ (verifiers w)) → (¬ (v ∈ (impls w)))))

-- [AGT-29] 产物类型闭集
--   原文：∀ s . is_deliverable(s) → artifact_kind(s) ∈ artifact_types
axiom F_AGT_29 : (∀ s : SId, ((is_deliverable s) → ((artifact_kind s) ∈ artifact_types)))

-- [AGT-30] 类型—审阅门绑定
--   原文：∀ t . t ∈ artifact_types → (gate_bound(t) ∧ (must_review(t) ∧ ¬human_signed(review_gate(t)) → ¬in_exec_face(t)))
axiom F_AGT_30 : (∀ t : SId, ((t ∈ artifact_types) → (And (gate_bound t) ((And (must_review t) (Not (human_signed (review_gate t)))) → (Not (in_exec_face t))))))

-- [AGT-31] 命令级人签覆盖
--   原文：∀ d . ∀ a . (invoked(a, d) ∧ must_review_cmd(d)) → pending_sign(d)
axiom F_AGT_31 : (∀ d : SId, (∀ a : SId, ((And (invoked a d) (must_review_cmd d)) → (pending_sign d))))

-- [AGT-32] 人签策略取值闭集
--   原文：∀ s . sign_policy(s) ∈ sign_policy_set
axiom F_AGT_32 : (∀ s : SId, ((sign_policy s) ∈ sign_policy_set))

-- [AGT-33] 要求—检查一一绑定
--   原文：∀ r . requirement(r) → (check(r) ≠ none ∧ decidable(check(r)))
axiom F_AGT_33 : (∀ r : SContent, ((requirement r) → (And (Ne (check r) none) (decidable (check r)))))

-- [AGT-34] 检查必为机械判据
--   原文：∀ r . ∀ c . (requirement(r) ∧ check(r) = c) → ¬llm_judge(c)
axiom F_AGT_34 : (∀ r : SContent, (∀ c : SClaim, ((And (requirement r) (Eq (check r) c)) → (Not (llm_judge c)))))

-- [AGT-35] 轮次原子与修复留痕
--   原文：(∀ t . ∀ c . call_in_turn(t, c) → result_in_turn(t, c)) ∧ (∀ r . repair(r) → traced(r))
axiom F_AGT_35 : (And (∀ t : Nat, (∀ c : SId, ((call_in_turn t c) → (result_in_turn t c)))) (∀ r : SContent, ((repair r) → (traced r))))

-- [AGT-36] 停滞判据
--   原文：∀ m . ∀ t . ∀ k . stalled(m, t, k) ⟺ ((k - last_progress(m, t)) > stall_threshold(m) ∧ ¬advanced(m, t))
axiom F_AGT_36 : (∀ m : SId, (∀ t : Nat, (∀ k : Nat, (Iff (stalled m t k) (And ((k - (last_progress m t)) > (stall_threshold m)) (Not (advanced m t)))))))

-- [AGT-37] 不收敛强制收口
--   原文：∀ w . same_result_count(w) ≥ nudge_after(w) → (nudged(w) ∧ (same_result_count(w) ≥ nudge_after(w) + close_after(w) → finalized(w)))
axiom F_AGT_37 : (∀ w : SId, (((same_result_count w) ≥ (nudge_after w)) → (And (nudged w) (((same_result_count w) ≥ ((nudge_after w) + (close_after w))) → (finalized w)))))

-- [AGT-38] 调用状态闭集与合法转移
--   原文：∀ c . call_state(c) ∈ call_state_set ∧ (transition(c, call_state(c), next_state(c)) → legal_edge(call_state(c), next_state(c)))
axiom F_AGT_38 (call_state_set : List SState) : (∀ c : SId, (And ((call_state c) ∈ call_state_set) ((transition c (call_state c) (next_state c)) → (legal_edge (call_state c) (next_state c)))))

-- [AGT-39] 一轮多调用上限
--   原文：∀ a . ∀ t . calls_in_turn(a, t) ≤ max_calls(a)
axiom F_AGT_39 : (∀ a : SId, (∀ t : Nat, ((calls_in_turn a t) ≤ (max_calls a))))

-- [AGT-40] 判卷分数定义域
--   原文：defined(score(b_id)) ⟺ (ledger_ok(b_id) ∧ judged(b_id) / total(b_content) ≥ min_ratio(b_id))
axiom F_AGT_40 (b_id : SId) (b_content : SContent) : (Iff (defined (score b_id)) (And (ledger_ok b_id) (((judged b_id) / (total b_content)) ≥ (min_ratio b_id))))

-- [AGT-42] 决策冲突
--   原文：decision.conflict(d1,d2) ⟺ same_scope(d1,d2) ∧ same_precondition(d1,d2) ∧ effects(d1) ≠ effects(d2)
axiom F_AGT_42 (d1 d2 : SId) : (Iff (decision.conflict d1 d2) (And (And (same_scope d1 d2) (same_precondition d1 d2)) (Ne (effects d1) (effects d2))))

-- [AGT-43] 决策双向包含冗余
--   原文：decision.redundant(d1,d2) ⟺ decision.subsumes(d1,d2) ∧ decision.subsumes(d2,d1)
axiom F_AGT_43 (d1 d2 : SId) : (Iff (decision.redundant d1 d2) (And (decision.subsumes d1 d2) (decision.subsumes d2 d1)))

-- [AGT-44] 决策收纳
--   原文：decision.subsumes(d1,d2) ⟺ same_scope(d1,d2) ∧ precondition(d2) ⊆ precondition(d1) ∧ effects(d1) ⊆ effects(d2)
axiom F_AGT_44 (d1 d2 : SId) : (Iff (decision.subsumes d1 d2) (And (And (same_scope d1 d2) (∀ sub1 : SId, (sub1 ∈ (precondition d2) → sub1 ∈ (precondition d1)))) (∀ sub2 : SContent, (sub2 ∈ (effects d1) → sub2 ∈ (effects d2)))))

-- [AGT-45] 并发硬上限
--   原文：active(l) ≤ limit(l)
axiom F_AGT_45 (l : SId) : ((active l) ≤ (limit l))

-- [AGT-46] 手册投影可复算
--   原文：∀ r . project(r) → (idempotent(r) ∧ (hand_edited(out(r)) → hash(out(r)) ≠ hash(render(r))))
axiom F_AGT_46 : (∀ r : SId, ((project r) → (And (idempotent r) ((hand_edited (out r)) → (Ne (hash (out r)) (hash (render r)))))))

-- [AGT-47] 闸段名与缺席口径现读
--   原文：(∀ g ∈ sg_Gates . sg.loaded(g) → (sg.chat_section(g) ∧ sg.tower_note(g) ∧ sg.policy_note(g))) ∧ (∀ g ∈ sg_Gates . ¬ sg.loaded(g) → sg.absent_only(g))
axiom F_AGT_47 (sg_Gates : List SId) : (And (∀ g : SId, (g ∈ sg_Gates → ((sg.loaded g) → (And (And (sg.chat_section g) (sg.tower_note g)) (sg.policy_note g))))) (∀ g : SId, (g ∈ sg_Gates → ((Not (sg.loaded g)) → (sg.absent_only g)))))

-- [AGT-48] 结构完备即过缺件即拦
--   原文：(∀ q ∈ sg_Queries . sg.complete(q) ⟺ (∀ f ∈ sg_Fields . sg.required(q, f) → sg.present(q, f))) ∧ (∀ q ∈ sg_Queries . sg.holds(q) ⟺ ¬ sg.complete(q)) ∧ (∀ q ∈ sg_Queries . ∀ f ∈ sg_Fields . sg.absent(q, f) → (sg.required(q, f) ∧ ¬ sg.present(q, f)))
axiom F_AGT_48 (sg_Queries sg_Fields : List SId) : (And (And (∀ q : SId, (q ∈ sg_Queries → (Iff (sg.complete q) (∀ f : SId, (f ∈ sg_Fields → ((sg.required q f) → (sg.present q f))))))) (∀ q : SId, (q ∈ sg_Queries → (Iff (sg.holds q) (Not (sg.complete q)))))) (∀ q : SId, (q ∈ sg_Queries → (∀ f : SId, (f ∈ sg_Fields → ((sg.absent q f) → (And (sg.required q f) (Not (sg.present q f)))))))))

-- [AGT-49] 读数闭集翻旗未接线即拒载
--   原文：(sg_mode ∈ sg_Modes) ∧ (∀ r ∈ sg_Readings . sg.reported(r) → r ∈ sg_ReadingSet) ∧ ¬ (sg.bench_calibrated ∧ sg_mode ∈ sg_ObserveSet)
axiom F_AGT_49 (sg_mode : SId) (sg_Modes sg_Readings sg_ReadingSet sg_ObserveSet : List SId) : (And (And (sg_mode ∈ sg_Modes) (∀ r : SId, (r ∈ sg_Readings → ((sg.reported r) → (r ∈ sg_ReadingSet))))) (Not (And sg.bench_calibrated (sg_mode ∈ sg_ObserveSet))))

-- [AGT-50] 动作闭集双出口
--   原文：(∀ q ∈ sg_Queries . sg.action_of(q) ∈ sg_Actions) ∧ (∀ r ∈ sg_Roles . r ∈ sg_Actions)
axiom F_AGT_50 (sg_Queries sg_Actions sg_Roles : List SId) : (And (∀ q : SId, (q ∈ sg_Queries → ((sg.action_of q) ∈ sg_Actions))) (∀ r : SId, (r ∈ sg_Roles → (r ∈ sg_Actions))))

-- [AGT-51] 桥在盘才起缺席如实
--   原文：(∀ b ∈ sg_Bridges . sg.started(b) → (sg.on_disk(b) ∧ sg.python_present(b))) ∧ (∀ b ∈ sg_Bridges . ¬ sg.python_present(b) → sg.absent_kind(b) ∈ sg_AbsentKinds)
axiom F_AGT_51 (sg_Bridges sg_AbsentKinds : List SId) : (And (∀ b : SId, (b ∈ sg_Bridges → ((sg.started b) → (And (sg.on_disk b) (sg.python_present b))))) (∀ b : SId, (b ∈ sg_Bridges → ((Not (sg.python_present b)) → ((sg.absent_kind b) ∈ sg_AbsentKinds)))))

-- [AGT-52] chat 腿影子读数不改席
--   原文：∀ i ∈ sg_Intents . ((sg.shadow(i) → sg.seat_after(i) = sg.seat_before(i)) ∧ (sg.decision(i) ∈ sg_ChatActions) ∧ (sg.decision(i) = sg_absent_value → ¬ sg.reads_max(i)))
axiom F_AGT_52 (sg_Intents sg_ChatActions : List SId) (sg_absent_value : SId) : (∀ i : SId, (i ∈ sg_Intents → (And (And ((sg.shadow i) → (Eq (sg.seat_after i) (sg.seat_before i))) ((sg.decision i) ∈ sg_ChatActions)) ((Eq (sg.decision i) sg_absent_value) → (Not (sg.reads_max i))))))

-- [AGT-53] 闸账键集即字段闭集
--   原文：(∀ r ∈ sg_Rows . (sg.row_keys(r) ⊆ sg_LedgerFields ∧ sg.append_only(r))) ∧ (∀ k ∈ sg_RequiredKeys . k ∈ sg_LedgerFields)
axiom F_AGT_53 (sg_Rows sg_LedgerFields sg_RequiredKeys : List SId) : (And (∀ r : SId, (r ∈ sg_Rows → (And (∀ sub1 : SId, (sub1 ∈ (sg.row_keys r) → sub1 ∈ sg_LedgerFields)) (sg.append_only r)))) (∀ k : SId, (k ∈ sg_RequiredKeys → (k ∈ sg_LedgerFields))))
