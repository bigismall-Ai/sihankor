/-
  LSE-14 正规取消（公式级定理，V1 lease＋evolution-control 批 2026-12-04）。

  公式（core/mathematical-model/lease.toml）：
    cancel(l) → object_state(l) = lease.cancelled ∧ count(commits(l)) = 0
                ∧ clean(l) ∧ stopped(l)

  定义出处：cancel(l) 表示账上存在一次成功取消事件；CancelEvent 携带取消前快照
  （零提交、干净、已停）与取消后终态。见 models/lease.lean。

  证明性质：成功取消事件的安全后条件由事件记录直接给出；不是把 cancel 定义成右式。
  本定理不声称“任意取消申请都成功”，也不声称 runtime refinement 已证。
  #print axioms 应为空（零公理、零 sorry）。
-/
set_option autoImplicit false

theorem F_LSE_14 (l : SContent) :
    cancel l →
      (((object_state l = lease.cancelled ∧ count (commits l) = 0) ∧ clean l) ∧ stopped l) := by
  rintro ⟨e, _he, rfl⟩
  exact ⟨⟨⟨e.cancelled_after, e.zero_commits⟩, e.clean_before⟩, e.stopped_before⟩

#print axioms F_LSE_14
