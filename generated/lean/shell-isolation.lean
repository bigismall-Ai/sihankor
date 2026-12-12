/-
  自动生成：py/lean_sketch.py（勿手改）｜书：shell-isolation｜公式 6 条

  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。
  语义档：开（core/law/sorts.toml，18 种类）——符号按种类词表映射成真 Lean 类型。
  引擎/Lean 判定不一致 0 条（无）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。
  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。

  类型层零件（真类型，不是桩）：
    SId : Type  —— sorts.toml 里 params=0 的不透明种类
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
axiom SId : Type

-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──
axiom shp.all_absolute : List SId → Prop
axiom shp.all_positive : SId → Prop
axiom shp.argv : SId → SId → List SId
axiom shp.available : SId → Prop
axiom shp.backend_of : SId → SId
axiom shp.bwrap_ok : SId → SId → Prop
axiom shp.denied_read_roots : SId → List SId
axiom shp.exceeds : SId → SId → Prop
axiom shp.expanded : SId → SId → Prop
axiom shp.face_ok : SId → SId → Prop
axiom shp.five_keys : SId → Prop
axiom shp.home_read_denied : SId → Prop
axiom shp.immutable_law_regexes : SId → List SId
axiom shp.in_sandbox : SId → SId → Prop
axiom shp.killed : SId → Prop
axiom shp.law_readonly : List SId → Prop
axiom shp.law_write_denied : SId → SId → Prop
axiom shp.limits_ok : SId → Prop
axiom shp.network_denied : SId → Prop
axiom shp.nonempty : List SId → Prop
axiom shp.paths_ok : SId → Prop
axiom shp.platform_ok : SId → Prop
axiom shp.profile_ok : SId → SId → Prop
axiom shp.ro_bound : List SId → Prop
axiom shp.rw_bound : List SId → SId → Prop
axiom shp.temp_roots : SId → List SId
axiom shp.unshared : List SId → Prop
axiom shp.wall_clamped : SId → SId → Prop
axiom shp.write_allow_literals : SId → List SId

-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────

-- [SHP-01] 上限齐备·越界即杀
--   原文：(∀ p ∈ shp_Policies . shp.limits_ok(p) ⟺ (shp.five_keys(p) ∧ shp.all_positive(p))) ∧ (∀ r ∈ shp_Runs . ∀ p ∈ shp_Policies . shp.exceeds(r, p) → shp.killed(r))
axiom F_SHP_01 (shp_Policies shp_Runs : List SId) : (And (∀ p : SId, (p ∈ shp_Policies → (Iff (shp.limits_ok p) (And (shp.five_keys p) (shp.all_positive p))))) (∀ r : SId, (r ∈ shp_Runs → (∀ p : SId, (p ∈ shp_Policies → ((shp.exceeds r p) → (shp.killed r)))))))

-- [SHP-02] 平台矩阵拒伪装
--   原文：∀ p ∈ shp_Policies . shp.platform_ok(p) ⟺ ((shp.backend_of(p) = shp_sandbox_exec ∨ shp.backend_of(p) = shp_bwrap) ∧ shp.available(shp.backend_of(p)))
axiom F_SHP_02 (shp_Policies : List SId) (shp_sandbox_exec shp_bwrap : SId) : (∀ p : SId, (p ∈ shp_Policies → (Iff (shp.platform_ok p) (And (Or (Eq (shp.backend_of p) shp_sandbox_exec) (Eq (shp.backend_of p) shp_bwrap)) (shp.available (shp.backend_of p))))))

-- [SHP-03] profile机械展开·末条命中
--   原文：∀ p ∈ shp_Policies . ∀ w ∈ shp_Workspaces . shp.profile_ok(p, w) ⟺ (shp.expanded(p, w) ∧ shp.law_write_denied(p, w) ∧ shp.home_read_denied(p) ∧ shp.network_denied(p))
axiom F_SHP_03 (shp_Policies shp_Workspaces : List SId) : (∀ p : SId, (p ∈ shp_Policies → (∀ w : SId, (w ∈ shp_Workspaces → (Iff (shp.profile_ok p w) (And (And (And (shp.expanded p w) (shp.law_write_denied p w)) (shp.home_read_denied p)) (shp.network_denied p)))))))

-- [SHP-04] 路径面四清单非空且绝对
--   原文：∀ p ∈ shp_Policies . shp.paths_ok(p) ⟺ (shp.nonempty(shp.denied_read_roots(p)) ∧ shp.nonempty(shp.temp_roots(p)) ∧ shp.all_absolute(shp.temp_roots(p)) ∧ shp.all_absolute(shp.write_allow_literals(p)) ∧ shp.nonempty(shp.immutable_law_regexes(p)))
axiom F_SHP_04 (shp_Policies : List SId) : (∀ p : SId, (p ∈ shp_Policies → (Iff (shp.paths_ok p) (And (And (And (And (shp.nonempty (shp.denied_read_roots p)) (shp.nonempty (shp.temp_roots p))) (shp.all_absolute (shp.temp_roots p))) (shp.all_absolute (shp.write_allow_literals p))) (shp.nonempty (shp.immutable_law_regexes p))))))

-- [SHP-05] bwrap按册装配
--   原文：∀ p ∈ shp_Policies . ∀ w ∈ shp_Workspaces . shp.bwrap_ok(p, w) ⟺ (shp.unshared(shp.argv(p, w)) ∧ shp.rw_bound(shp.argv(p, w), w) ∧ shp.ro_bound(shp.argv(p, w)) ∧ shp.law_readonly(shp.argv(p, w)))
axiom F_SHP_05 (shp_Policies shp_Workspaces : List SId) : (∀ p : SId, (p ∈ shp_Policies → (∀ w : SId, (w ∈ shp_Workspaces → (Iff (shp.bwrap_ok p w) (And (And (And (shp.unshared (shp.argv p w)) (shp.rw_bound (shp.argv p w) w)) (shp.ro_bound (shp.argv p w))) (shp.law_readonly (shp.argv p w))))))))

-- [SHP-06] 两面分离
--   原文：∀ p ∈ shp_Policies . ∀ f ∈ shp_Faces . shp.face_ok(p, f) ⟺ ((f = shp_model → shp.in_sandbox(p, f)) ∧ (f = shp_accept → (¬ shp.in_sandbox(p, f) ∧ shp.wall_clamped(p, f))))
axiom F_SHP_06 (shp_Policies shp_Faces : List SId) (shp_model shp_accept : SId) : (∀ p : SId, (p ∈ shp_Policies → (∀ f : SId, (f ∈ shp_Faces → (Iff (shp.face_ok p f) (And ((Eq f shp_model) → (shp.in_sandbox p f)) ((Eq f shp_accept) → (And (Not (shp.in_sandbox p f)) (shp.wall_clamped p f)))))))))
