/-
  AGT-25 成员态闭集（公式级定理，U3 agent-runtime 批 2026-12-04）。

  公式（core/mathematical-model/agent-runtime.toml）：
    member(m) → (object_state(m) = agt.running ∨ object_state(m) = agt.idle ∨
                 object_state(m) = agt.removed)
  定义出处：SState 是 running／idle／removed 三构造子的归纳类型，三常量
  agt.running／agt.idle／agt.removed 分别指三个构造子（出处
  core/law/orchestration-policy.toml [member_states].closed_set）；object_state
  取内容记录的状态字段。见 core/law/axioms/models/agent-runtime.lean。

  证明边界：这是**定义式定理**——把「成员态闭集」从公理改写成三构造子穷举，
  不新增数学保证；证的是 Lean 模型里「SState 的每个值都是这三态之一」，
  不是运行时状态表的抽取。三构造子穷举是真证明（照 NPL-17 先例）。
  #print axioms 仅 propext（核心档既有；无新数学假设、无 sorry、无 axiom 引入）。
-/
set_option autoImplicit false

theorem F_AGT_25 (m : SContent) :
    member m → ((object_state m = agt.running ∨ object_state m = agt.idle) ∨
      object_state m = agt.removed) := by
  intro _
  cases h : object_state m
  · exact Or.inl (Or.inl rfl)
  · exact Or.inl (Or.inr rfl)
  · exact Or.inr rfl

#print axioms F_AGT_25
