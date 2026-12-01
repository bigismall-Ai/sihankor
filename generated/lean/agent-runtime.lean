/-
  自动生成：py/lean_sketch.py（勿手改）｜书：agent-runtime｜公式 43 条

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

  本册改写/降级 18 处（逐条注释在公理上方）：
    · AGT-06：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · AGT-07：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · AGT-14：算子 `+` 在论域上不可见，译作桩 `uAdd`（只保元数）
    · AGT-03：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
    · AGT-15：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
    · AGT-20：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
    · AGT-27：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · AGT-27：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · AGT-29：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
    · AGT-36：算子 `-` 在论域上不可见，译作桩 `uSub`（只保元数）
    · AGT-36：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
    · AGT-37：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · AGT-37：算子 `+` 在论域上不可见，译作桩 `uAdd`（只保元数）
    · AGT-39：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
    · AGT-40：算子 `/` 在论域上不可见，译作桩 `uDiv`（只保元数）
    · AGT-40：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
    · AGT-44：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
    · AGT-45：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
-/

set_option autoImplicit false

-- ── 骨架零件 ──────────────────────────────────────────────
axiom U : Type
axiom Mem : U → U → Prop
axiom Subset : U → U → Prop
axiom Pair : U → U → U
axiom boolOf : Prop → U
axiom uBool : U → Prop
axiom uAdd : U → U → U
axiom uSub : U → U → U
axiom uDiv : U → U → U
axiom uLe : U → U → Prop
axiom uGe : U → U → Prop
axiom uGt : U → U → Prop

-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──
axiom L : U
axiom active : U → U
axiom advanced : U → U → Prop
axiom agt.idle : U
axiom agt.removed : U
axiom agt.running : U
axiom artifact_kind : U → U
axiom budget : U → U
axiom call_in_turn : U → U → Prop
axiom call_state : U → U
axiom calls_in_turn : U → U → U
axiom cancelled : U → Prop
axiom canon : U → U
axiom charter : U → U
axiom check : U → U
axiom child : U → U → Prop
axiom close_after : U → U
axiom committed : U → Prop
axiom completed : U → Prop
axiom count : U → U
axiom ctx : U → U → U
axiom ctx_recorded : U → U → Prop
axiom ctx_version : U → U → U
axiom decidable : U → Prop
axiom decision.conflict : U → U → Prop
axiom decision.redundant : U → U → Prop
axiom decision.subsumes : U → U → Prop
axiom declared : U → Prop
axiom declared_effect : U → U
axiom declared_risk : U → U
axiom defined : U → Prop
axiom delegate : U → U → Prop
axiom deliverable : U → U
axiom effect : U → Prop
axiom epoch : U → U
axiom ev : U → U → U
axiom finalized : U → Prop
axiom gate_bound : U → Prop
axiom hash : U → U
axiom human_signed : U → Prop
axiom impls : U → U
axiom in_exec_face : U → Prop
axiom intent.C : U
axiom intent.envelope : U → U
axiom intent.state : U → U
axiom invoked : U → U → Prop
axiom judged : U → U
axiom last_progress : U → U → U
axiom ledger_ok : U → Prop
axiom legal_edge : U → U → Prop
axiom limit : U → U
axiom llm_judge : U → Prop
axiom lock : U → U
axiom max_calls : U → U
axiom max_turns : U → U
axiom member : U → Prop
axiom mentioned : U → Prop
axiom min_ratio : U → U
axiom moved : U → U → U → Prop
axiom must_review : U → Prop
axiom must_review_cmd : U → Prop
axiom next_state : U → U
axiom nil : U
axiom nudge_after : U → U
axiom nudged : U → Prop
axiom u_open : U → U  -- 原 open
axiom output : U → U
axiom pending_sign : U → Prop
axiom plate_at : U → U → U
axiom plate_sha : U → U
axiom plate_table : U → U
axiom precondition : U → U
axiom push_tool : U → Prop
axiom rec : U → U
axiom ref : U → U
axiom refs : U → U
axiom repair : U → Prop
axiom report : U → U
axiom requirement : U → Prop
axiom resolvable : U → Prop
axiom responded_tokens : U → U → U
axiom result_in_turn : U → U → Prop
axiom review_gate : U → U
axiom same_precondition : U → U → Prop
axiom same_result_count : U → U
axiom same_scope : U → U → Prop
axiom score : U → U
axiom sealed : U → Prop
axiom sess : U → U
axiom sign_policy : U → U
axiom signed : U → U → Prop
axiom signed_tree : U → U
axiom silent : U → Prop
axiom spent : U → U → U
axiom stall_threshold : U → U
axiom stalled : U → U → U → Prop
axiom start : U → Prop
axiom state : U → U
axiom subj : U → U
axiom summed : U → U → Prop
axiom tokens : U → U
axiom tools : U → U
axiom total : U → U
axiom traced : U → Prop
axiom transition : U → U → U → Prop
axiom tree : U → U
axiom turn : U → U → Prop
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

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [AGT-01] 代理必有章程
--   原文：start(a) → declared(charter(a))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_01 (a : U) : ((start a) → (declared (charter a)))

-- [AGT-02] 工具必在铭牌
--   原文：invoked(a, d) → declared(d)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_02 (a d : U) : ((invoked a d) → (declared d))

-- [AGT-04] 上下文钉版
--   原文：turn(a, t) → declared(ctx_version(a, t))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_04 (a t : U) : ((turn a t) → (declared (ctx_version a t)))

-- [AGT-05] 委派不扩权
--   原文：delegate(a, b) → tools(b) ⊆ tools(a)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_05 (a b : U) : ((delegate a b) → (Subset (tools b) (tools a)))

-- [AGT-06] 预算不可越
--   原文：spent(a, t) ≤ budget(a)
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_AGT_06 (a t : U) : (uLe (spent a t) (budget a))

-- [AGT-07] 轮数有上限
--   原文：turns(a) ≤ max_turns(a)
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_AGT_07 (a : U) : (uLe (turns a) (max_turns a))

-- [AGT-08] 取消必传播
--   原文：cancelled(p) → ∀ c . child(c, p) → cancelled(c)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_08 (p : U) : ((cancelled p) → (∀ c : U, ((child c p) → (cancelled c))))

-- [AGT-10] 副作用须人签
--   原文：effect(d) ∧ invoked(a, d) → ∃ s . signed(s, d)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_10 (d a : U) : ((And (effect d) (invoked a d)) → (∃ s : U, (signed s d)))

-- [AGT-11] 提交绑树
--   原文：committed(c) → tree(c) = signed_tree(c)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_11 (c : U) : ((committed c) → (Eq (tree c) (signed_tree c)))

-- [AGT-12] 不推远程
--   原文：¬∃ p . push_tool(p)
axiom F_AGT_12 : (Not (∃ p : U, (push_tool p)))

-- [AGT-13] 上下文只记引用
--   原文：ctx_recorded(a, t) → resolvable(ref(ctx(a, t)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_13 (a t : U) : ((ctx_recorded a t) → (resolvable (ref (ctx a t))))

-- [AGT-14] 花费按上下文复算
--   原文：spent(a, t) = tokens(ctx(a, t)) + responded_tokens(a, t)
--   注：算子 `+` 在论域上不可见，译作桩 `uAdd`（只保元数）
axiom F_AGT_14 (a t : U) : (Eq (spent a t) (uAdd (tokens (ctx a t)) (responded_tokens a t)))

-- [AGT-03] 每步必入账
--   原文：invoked(a, d) → ∃ e . e ∈ L ∧ rec(e) = (a, d)
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_03 (a d : U) : ((invoked a d) → (∃ e : U, (And (Mem e L) (Eq (rec e) (Pair a d)))))

-- [AGT-15] 执行面自述
--   原文：(sealed(e) ⟺ (declared(declared_effect(e)) ∧ declared(declared_risk(e)) ∧ (declared_effect(e), declared_risk(e)) = plate_at(epoch(sess(e)), subj(e)) ∧ plate_sha(e) = hash(canon((subj(e), declared_effect(e), declared_risk(e)))))) ∧ (invoked(a, d) → ∃ x . x ∈ L ∧ rec(x) = (a, d) ∧ sealed(x))
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_15 (e a d : U) : (And (Iff (sealed e) (And (And (And (declared (declared_effect e)) (declared (declared_risk e))) (Eq (Pair (declared_effect e) (declared_risk e)) (plate_at (epoch (sess e)) (subj e)))) (Eq (plate_sha e) (hash (canon (Pair (subj e) (Pair (declared_effect e) (declared_risk e)))))))) ((invoked a d) → (∃ x : U, (And (And (Mem x L) (Eq (rec x) (Pair a d))) (sealed x)))))

-- [AGT-16] 纪元分表
--   原文：epoch(s) = hash(canon(plate_table(s))) ∧ hash(canon(lock(epoch(s)))) = epoch(s) ∧ (epoch(s1) ≠ epoch(s2) → ¬summed(report(s1), report(s2)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_16 (s s1 s2 : U) : (And (And (Eq (epoch s) (hash (canon (plate_table s)))) (Eq (hash (canon (lock (epoch s)))) (epoch s))) ((Ne (epoch s1) (epoch s2)) → (Not (summed (report s1) (report s2)))))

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
--   原文：completed(s) → ∃ c . c ∈ wo.accept(wo(s)) ∧ ev(c, deliverable(s)) = pass
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_19 (s pass : U) : ((completed s) → (∃ c : U, (And (Mem c (wo.accept (wo s))) (Eq (ev c (deliverable s)) pass))))

-- [AGT-20] 失败留证
--   原文：wo.failed(b) → ∃ e . e ∈ refs(L) ∧ rec(e) = (b, c, output(b))
--   注：元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_20 (b c : U) : ((wo.failed b) → (∃ e : U, (And (Mem e (refs L)) (Eq (rec e) (Pair b (Pair c (output b)))))))

-- [AGT-21] 闲置零消耗
--   原文：state(a) = agt.idle → ∀ d . ¬invoked(a, d)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_21 (a : U) : ((Eq (state a) agt.idle) → (∀ d : U, (Not (invoked a d))))

-- [AGT-22] 提及即唤醒
--   原文：mentioned(a) → state(a) ≠ agt.idle
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_22 (a : U) : ((mentioned a) → (Ne (state a) agt.idle))

-- [AGT-23] 团队静默判据
--   原文：silent(t) ⟺ ∀ m . ¬advanced(m, t)
axiom F_AGT_23 (t : U) : (Iff (silent t) (∀ m : U, (Not (advanced m t))))

-- [AGT-24] 静默且未完成才催
--   原文：silent(t) → (nudged(t) ⟺ ¬completed(task))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_24 (t task : U) : ((silent t) → (Iff (nudged t) (Not (completed task))))

-- [AGT-25] 成员态闭集
--   原文：member(m) → (state(m) = agt.running ∨ state(m) = agt.idle ∨ state(m) = agt.removed)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_25 (m : U) : ((member m) → (Or (Or (Eq (state m) agt.running) (Eq (state m) agt.idle)) (Eq (state m) agt.removed)))

-- [AGT-26] 终态不可复活
--   原文：¬moved(m, agt.removed, agt.running) ∧ ¬moved(m, agt.removed, agt.idle)
axiom F_AGT_26 (m : U) : (And (Not (moved m agt.removed agt.running)) (Not (moved m agt.removed agt.idle)))

-- [AGT-27] 验证者配比
--   原文：count(impls(w)) ≥ impl_min ∧ count(impls(w)) ≤ impl_max ∧ (∃ v . v ∈ verifiers(w))
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_AGT_27 (w impl_min impl_max : U) : (And (And (uGe (count (impls w)) impl_min) (uLe (count (impls w)) impl_max)) (∃ v : U, (Mem v (verifiers w))))

-- [AGT-28] 验证者不兼任
--   原文：∀ v . v ∈ verifiers(w) → v ∉ impls(w)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_28 (w : U) : (∀ v : U, ((Mem v (verifiers w)) → (Not (Mem v (impls w)))))

-- [AGT-29] 产物类型闭集
--   原文：∀ s . deliverable(s) → artifact_kind(s) ∈ artifact_types
--   注：项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_29 (artifact_types : U) : (∀ s : U, ((uBool (deliverable s)) → (Mem (artifact_kind s) artifact_types)))

-- [AGT-30] 类型—审阅门绑定
--   原文：∀ t . t ∈ artifact_types → (gate_bound(t) ∧ (must_review(t) ∧ ¬human_signed(review_gate(t)) → ¬in_exec_face(t)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_30 (artifact_types : U) : (∀ t : U, ((Mem t artifact_types) → (And (gate_bound t) ((And (must_review t) (Not (human_signed (review_gate t)))) → (Not (in_exec_face t))))))

-- [AGT-31] 命令级人签覆盖
--   原文：∀ d . ∀ a . (invoked(a, d) ∧ must_review_cmd(d)) → pending_sign(d)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_31 : (∀ d : U, (∀ a : U, ((And (invoked a d) (must_review_cmd d)) → (pending_sign d))))

-- [AGT-32] 人签策略取值闭集
--   原文：∀ s . sign_policy(s) ∈ sign_policy_set
axiom F_AGT_32 (sign_policy_set : U) : (∀ s : U, (Mem (sign_policy s) sign_policy_set))

-- [AGT-33] 要求—检查一一绑定
--   原文：∀ r . requirement(r) → (check(r) ≠ nil ∧ decidable(check(r)))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_33 : (∀ r : U, ((requirement r) → (And (Ne (check r) nil) (decidable (check r)))))

-- [AGT-34] 检查必为机械判据
--   原文：∀ r . ∀ c . (requirement(r) ∧ check(r) = c) → ¬llm_judge(c)
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_34 : (∀ r : U, (∀ c : U, ((And (requirement r) (Eq (check r) c)) → (Not (llm_judge c)))))

-- [AGT-35] 轮次原子与修复留痕
--   原文：(∀ t . ∀ c . call_in_turn(t, c) → result_in_turn(t, c)) ∧ (∀ r . repair(r) → traced(r))
--   注：`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）
axiom F_AGT_35 : (And (∀ t : U, (∀ c : U, ((call_in_turn t c) → (result_in_turn t c)))) (∀ r : U, ((repair r) → (traced r))))

-- [AGT-36] 停滞判据
--   原文：∀ m . ∀ t . ∀ k . stalled(m, t, k) ⟺ ((k - last_progress(m, t)) > stall_threshold(m) ∧ ¬advanced(m, t))
--   注：算子 `-` 在论域上不可见，译作桩 `uSub`（只保元数）
--   注：算子 `>` 在论域上不可见，译作桩 `uGt`（只保元数）
axiom F_AGT_36 : (∀ m : U, (∀ t : U, (∀ k : U, (Iff (stalled m t k) (And (uGt (uSub k (last_progress m t)) (stall_threshold m)) (Not (advanced m t)))))))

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
--   原文：defined(score(b)) ⟺ (ledger_ok(b) ∧ judged(b) / total(b) ≥ min_ratio(b))
--   注：算子 `/` 在论域上不可见，译作桩 `uDiv`（只保元数）
--   注：算子 `≥` 在论域上不可见，译作桩 `uGe`（只保元数）
axiom F_AGT_40 (b : U) : (Iff (defined (score b)) (And (ledger_ok b) (uGe (uDiv (judged b) (total b)) (min_ratio b))))

-- [AGT-42] 决策冲突
--   原文：decision.conflict(d1,d2) ⟺ same_scope(d1,d2) ∧ same_precondition(d1,d2) ∧ effect(d1) ≠ effect(d2)
axiom F_AGT_42 (d1 d2 : U) : (Iff (decision.conflict d1 d2) (And (And (same_scope d1 d2) (same_precondition d1 d2)) (Ne (effect d1) (effect d2))))

-- [AGT-43] 决策双向包含冗余
--   原文：decision.redundant(d1,d2) ⟺ decision.subsumes(d1,d2) ∧ decision.subsumes(d2,d1)
axiom F_AGT_43 (d1 d2 : U) : (Iff (decision.redundant d1 d2) (And (decision.subsumes d1 d2) (decision.subsumes d2 d1)))

-- [AGT-44] 决策收纳
--   原文：decision.subsumes(d1,d2) ⟺ same_scope(d1,d2) ∧ precondition(d2) ⊆ precondition(d1) ∧ effect(d1) ⊆ effect(d2)
--   注：谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）
axiom F_AGT_44 (d1 d2 : U) : (Iff (decision.subsumes d1 d2) (And (And (same_scope d1 d2) (Subset (precondition d2) (precondition d1))) (Subset (boolOf (effect d1)) (boolOf (effect d2)))))

-- [AGT-45] 并发硬上限
--   原文：active(l) ≤ limit(l)
--   注：算子 `≤` 在论域上不可见，译作桩 `uLe`（只保元数）
axiom F_AGT_45 (l : U) : (uLe (active l) (limit l))
