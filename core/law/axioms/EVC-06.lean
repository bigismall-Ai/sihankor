/-
  EVC-06 定时律（公式级定理，V1 lease＋evolution-control 批 2026-12-04）。

  公式（core/mathematical-model/evolution-control.toml）：
    timer_fire(t) → emit_event(t) ∧ ¬ start_run(t)

  定义出处：TriggerEffect 保留 emit／start 两个构造子；theTriggerEffects 是具体效果账，
  定时器 1／2 只落 emit，另一来源 99 落 start。见 models/evolution-control.lean。

  证明性质：由效果账逐项判定；不是把 start_run 定义成常假，也没有删掉 start 分支。
  本定理不声称运行时 py/evolution.py 的 refinement 已证。
  #print axioms 只应列 propext（核心 simp 引理带来的标准公理）；无新增数学假设、零 sorry。
-/
set_option autoImplicit false

theorem F_EVC_06 (t : SId) : timer_fire t → emit_event t ∧ ¬ start_run t := by
  intro h
  have ht : t = 1 ∨ t = 2 := by
    simpa [timer_fire, theFiredTimers] using h
  rcases ht with rfl | rfl <;> simp [emit_event, start_run, theTriggerEffects]

#print axioms F_EVC_06
