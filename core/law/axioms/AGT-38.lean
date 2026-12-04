/-
  AGT-38 调用状态闭集与合法转移（公式级定理，U3 agent-runtime 批 2026-12-04）。

  公式（core/mathematical-model/agent-runtime.toml）：
    ∀ c . call_state(c) ∈ call_state_set ∧
          (transition(c, call_state(c), next_state(c)) →
           legal_edge(call_state(c), next_state(c)))
  定义出处：call_state_set 是定义层常量（sorts 只有一个 state 种类，本模型与
  成员态共用三构造子 running／idle／removed，见定义层头注「状态种类合并」）；
  call_state／next_state 取调用记录的前后态字段；transition 取「调用 c 的前态→
  后态」这一对；legal_edge 取所有调用转移对的像。见
  core/law/axioms/models/agent-runtime.lean。

  证明边界：第一合取是**三构造子穷举**（真证明：调用态必是三态之一）；
  第二合取是**定义式**——legal_edge 按 transition 的像定义，「转移边必合法」
  由定义直接给出（见证 c），不建具体转移表、不证运行时转移表与策略表一致。
  公式原文与全称域不变；call_state_set 由链接件 symbol_map 指到定义层常量。
  #print axioms 仅 propext（核心档既有；无新数学假设、无 sorry、无 axiom 引入）。
-/
set_option autoImplicit false

theorem F_AGT_38 : ∀ c : SId,
    call_state c ∈ call_state_set ∧
      (transition c (call_state c) (next_state c) → legal_edge (call_state c) (next_state c)) := by
  intro c
  constructor
  · cases h : call_state c <;> simp [call_state_set]
  · intro _
    exact ⟨c, rfl, rfl⟩

#print axioms F_AGT_38
