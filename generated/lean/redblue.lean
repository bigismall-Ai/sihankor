/-
  自动生成：py/lean_sketch.py（勿手改）｜书：redblue｜公式 7 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SContent SId : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom SId : Type

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom rb.absent_kind : SId → SId
axiom rb.absent_row : SId → Prop
axiom rb.appears_in : SId → SContent → Prop
axiom rb.backend : SId → SId
axiom rb.body_of : SId → SContent
axiom rb.book_of : SId → SContent
axiom rb.bucket : SId → SId
axiom rb.compose : SContent → SContent → SContent
axiom rb.digest : SId → SContent
axiom rb.marked : SId → Prop
axiom rb.ok_row : SId → Prop
axiom rb.one_call : SId → Prop
axiom rb.preamble_of : SId → SContent
axiom rb.prev_of : SId → SContent
axiom rb.probe_dead : SId → Prop
axiom rb.probe_ok : SId → Prop
axiom rb.prompt_of : SId → SContent
axiom rb.rc : SId → SId
axiom rb.recorded_both : SId → Prop
axiom rb.row_hash : SContent → SContent → SContent → SContent
axiom rb.same_text : SId → Prop
axiom rb.session_distinct : SId → Prop
axiom rb.spec_ok : SId → Prop
axiom rb.task_of : SId → SContent
axiom rb.written_blue : SId → Prop
axiom rb.written_diff : SId → Prop
axiom rb.written_red : SId → Prop

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [RBL-01] 后端闭集
--   原文：(∀ r ∈ rb_Runs . rb.backend(r) ∈ rb_Backends) ∧ (∀ b ∈ rb_Backends . (rb.spec_ok(b) ∧ rb.probe_ok(b)))
axiom F_RBL_01 (rb_Runs rb_Backends : List SId) : (And (∀ r : SId, (r ∈ rb_Runs → ((rb.backend r) ∈ rb_Backends))) (∀ b : SId, (b ∈ rb_Backends → (And (rb.spec_ok b) (rb.probe_ok b)))))

-- [RBL-02] 席位独立
--   原文：∀ s ∈ rb_Seats . (rb.one_call(s) ∧ rb.session_distinct(s) ∧ (∀ m ∈ rb_Marks . ¬ rb.appears_in(m, rb.book_of(s))))
axiom F_RBL_02 (rb_Seats rb_Marks : List SId) : (∀ s : SId, (s ∈ rb_Seats → (And (And (rb.one_call s) (rb.session_distinct s)) (∀ m : SId, (m ∈ rb_Marks → (Not (rb.appears_in m (rb.book_of s))))))))

-- [RBL-03] 喂书构成
--   原文：∀ s ∈ rb_Seats . rb.prompt_of(s) = rb.compose(rb.preamble_of(s), rb.book_of(s))
axiom F_RBL_03 (rb_Seats : List SId) : (∀ s : SId, (s ∈ rb_Seats → (Eq (rb.prompt_of s) (rb.compose (rb.preamble_of s) (rb.book_of s)))))

-- [RBL-04] 差异四桶恰分
--   原文：∀ i ∈ rb_Items . (((i ∈ rb_red_ids ∧ i ∉ rb_blue_ids) → rb.bucket(i) = rb_red_only) ∧ ((i ∉ rb_red_ids ∧ i ∈ rb_blue_ids) → rb.bucket(i) = rb_blue_only) ∧ ((i ∈ rb_red_ids ∧ i ∈ rb_blue_ids) → ((rb.same_text(i) → rb.bucket(i) = rb_same_agree) ∧ (¬ rb.same_text(i) → rb.bucket(i) = rb_same_divergent))))
axiom F_RBL_04 (rb_Items rb_red_ids rb_blue_ids : List SId) (rb_red_only rb_blue_only rb_same_agree rb_same_divergent : SId) : (∀ i : SId, (i ∈ rb_Items → (And (And ((And (i ∈ rb_red_ids) (¬ (i ∈ rb_blue_ids))) → (Eq (rb.bucket i) rb_red_only)) ((And (¬ (i ∈ rb_red_ids)) (i ∈ rb_blue_ids)) → (Eq (rb.bucket i) rb_blue_only))) ((And (i ∈ rb_red_ids) (i ∈ rb_blue_ids)) → (And ((rb.same_text i) → (Eq (rb.bucket i) rb_same_agree)) ((Not (rb.same_text i)) → (Eq (rb.bucket i) rb_same_divergent)))))))

-- [RBL-05] 运行账哈希链
--   原文：∀ e ∈ rb_Rows . rb.digest(e) = rb.row_hash(rb.prev_of(e), rb.task_of(e), rb.body_of(e))
axiom F_RBL_05 (rb_Rows : List SId) : (∀ e : SId, (e ∈ rb_Rows → (Eq (rb.digest e) (rb.row_hash (rb.prev_of e) (rb.task_of e) (rb.body_of e)))))

-- [RBL-06] 缺席分流
--   原文：∀ x ∈ rb_Rows . ((rb.probe_dead(x) → rb.absent_kind(x) = rb_absent_backend) ∧ (¬ rb.probe_dead(x) ∧ rb.rc(x) = rb_rc_timeout → rb.absent_kind(x) = rb_absent_timeout) ∧ (¬ rb.probe_dead(x) ∧ rb.rc(x) ≠ rb_rc_timeout ∧ rb.marked(x) → rb.absent_kind(x) = rb_absent_credential) ∧ (¬ rb.probe_dead(x) ∧ rb.rc(x) ≠ rb_rc_timeout ∧ ¬ rb.marked(x) → rb.absent_kind(x) = rb_absent_failed) ∧ rb.absent_kind(x) ∈ rb_AbsenceKinds)
axiom F_RBL_06 (rb_Rows : List SId) (rb_absent_backend rb_rc_timeout rb_absent_timeout rb_absent_credential rb_absent_failed : SId) (rb_AbsenceKinds : List SId) : (∀ x : SId, (x ∈ rb_Rows → (And (And (And (And ((rb.probe_dead x) → (Eq (rb.absent_kind x) rb_absent_backend)) ((And (Not (rb.probe_dead x)) (Eq (rb.rc x) rb_rc_timeout)) → (Eq (rb.absent_kind x) rb_absent_timeout))) ((And (And (Not (rb.probe_dead x)) (Ne (rb.rc x) rb_rc_timeout)) (rb.marked x)) → (Eq (rb.absent_kind x) rb_absent_credential))) ((And (And (Not (rb.probe_dead x)) (Ne (rb.rc x) rb_rc_timeout)) (Not (rb.marked x))) → (Eq (rb.absent_kind x) rb_absent_failed))) ((rb.absent_kind x) ∈ rb_AbsenceKinds))))

-- [RBL-07] 产物三件与录音
--   原文：∀ e ∈ rb_Rows . ((rb.ok_row(e) → (rb.written_red(e) ∧ rb.written_blue(e) ∧ rb.written_diff(e) ∧ rb.recorded_both(e))) ∧ (rb.absent_row(e) → (¬ rb.written_red(e) ∧ ¬ rb.written_blue(e))))
axiom F_RBL_07 (rb_Rows : List SId) : (∀ e : SId, (e ∈ rb_Rows → (And ((rb.ok_row e) → (And (And (And (rb.written_red e) (rb.written_blue e)) (rb.written_diff e)) (rb.recorded_both e))) ((rb.absent_row e) → (And (Not (rb.written_red e)) (Not (rb.written_blue e)))))))
