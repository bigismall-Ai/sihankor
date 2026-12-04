/-
  AGT-29 产物类型闭集（公式级定理，U3 agent-runtime 批 2026-12-04）。

  公式（core/mathematical-model/agent-runtime.toml）：
    ∀ s . is_deliverable(s) → artifact_kind(s) ∈ artifact_types
  定义出处：artifact_types 是定义层常量，取
  core/law/orchestration-policy.toml [artifact_types].closed_set＝{spec, score_row}；
  artifact_kind 保留输入的产物类型字段、其余字段规范化（随输入变化，不是常函数）；
  is_deliverable 读交付物标记位。见 core/law/axioms/models/agent-runtime.lean。

  证明边界：这是**定义式定理**——闭集与产物类型字段都在定义层落地，证的是
  「凡交付物的产物类型都落在声明的两型里」。模型把生产类型的值域限定在两个
  构造子（spec／score_row）；不是运行时策略表抽取，也不判「内容对不对」。
  公式原文与全称域不变；符号名 artifact_types 由链接件 symbol_map 指到定义层常量
  （与 NPL-17 把 deny／ask／allow 指到定义层常量同一机制）。
  #print axioms 仅 propext（核心档既有；无新数学假设、无 sorry、无 axiom 引入）。
-/
set_option autoImplicit false

theorem F_AGT_29 : ∀ s : SId, is_deliverable s → artifact_kind s ∈ artifact_types := by
  intro s _
  cases hk : s.kind <;> simp [artifact_kind, artifact_types, mkId, hk]

#print axioms F_AGT_29
