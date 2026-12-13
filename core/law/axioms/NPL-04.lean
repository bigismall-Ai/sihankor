/-
  NPL-04 合法共存（公式级定理；R40-L1b 批按 RUL device-identity-by-mount 甲第六节，
  以订正件 device-identity-mount-npl04-fix.md 的新式子为准）。

  公式（core/mathematical-model/nameplate-registry.toml）：
    admit(i) ∧ admit(j) ∧ In(i) = In(j) ∧ Out(i) = Out(j) ∧ Acc(i) ≠ Acc(j) → coexist(i, j)

  订正依据（订正件 §一）：甲给的式子前件少了两个 admit，结论 coexist 里却带着——
  按 NPL-08 的定义推不出来（Lean 实跑报 unsolved goals）。补的正是「进得了册」这个前提，
  与甲 §二第 3 条「进不了册的不参与判重」同一把尺，不是放宽。

  定义出处：coexist（NPL-08）／dup（NPL-02）见 models/nameplate.lean，
  In／Out／u_Acc 见同件（RUL 甲 §二：身份三格）。
  证明边界：定义式定理——前提给出两台都进册、同口、验收面不同，结论按 coexist／dup 展开即
  「不是（都进册 ∧ id_of 相等）」；id_of 相等蕴含 Acc 相等，与前提的 Acc 不等当场否掉。
  证的是 Lean 模型里的定义展开，不是运行时登记表的实现。#print axioms 应为空。
-/
set_option autoImplicit false

theorem F_NPL_04 (i j : SId) :
    (((u_admit i ∧ u_admit j) ∧ In i = In j) ∧ Out i = Out j) ∧ u_Acc i ≠ u_Acc j →
      coexist i j := by
  rintro ⟨⟨⟨⟨hi, hj⟩, _hin⟩, _hout⟩, hacc⟩
  refine ⟨⟨hi, hj⟩, ?_⟩
  intro hdup
  obtain ⟨⟨_, _⟩, hid⟩ := hdup
  exact hacc (congrArg Prod.snd hid)

#print axioms F_NPL_04
