/-
  AGT-32 人签策略取值闭集（公式级定理，U3 agent-runtime 批 2026-12-04）。

  公式（core/mathematical-model/agent-runtime.toml）：
    ∀ s . sign_policy(s) ∈ sign_policy_set
  定义出处：sign_policy_set 是定义层常量，取
  core/law/orchestration-policy.toml [sign_policy].closed_set＝
  {request_review, await_sign}；sign_policy 保留输入的人签策略字段、其余字段
  规范化（随输入变化，不是常函数）。见 core/law/axioms/models/agent-runtime.lean。

  证明边界：这是**定义式定理**——闭集与策略字段都在定义层落地，证的是
  「人签策略取值只落在声明的两档里」。闭集不设「总放行」档（与我方提交须人签
  相抵，出处 orchestration-policy.toml 注释）；不是运行时配置读取。
  符号名 sign_policy_set 由链接件 symbol_map 指到定义层常量。
  #print axioms 仅 propext（核心档既有；无新数学假设、无 sorry、无 axiom 引入）。
-/
set_option autoImplicit false

theorem F_AGT_32 : ∀ s : SId, sign_policy s ∈ sign_policy_set := by
  intro s
  cases hs : s.sign <;> simp [sign_policy, sign_policy_set, mkId, hs]

#print axioms F_AGT_32
