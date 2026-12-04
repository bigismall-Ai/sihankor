/-
  NPL-17 权限判定序闭集（公式级定理，B1 批 2026-12-04）。

  公式：((perm_verdict(r) = deny ∨ perm_verdict(r) = ask) ∨ perm_verdict(r) = allow)
        ∧ (perm_conflict(r, s) → decided_by(r, s) = stricter_of(perm_verdict(r), perm_verdict(s)))
  定义出处：SVerdict 是 deny／ask／allow 三构造子的归纳类型（sorts.toml verdict
  「三档之一」）；perm_verdict 取铭牌自带判值；stricter_of／decided_by 按
  NPL-17 附注「冲突按禁止＞询问＞允许取严」落地。见 core/law/axioms/models/nameplate.lean。

  证明边界：第一合取「判值只有三档」是真证明——对任意铭牌判值做三构造子穷举；
  第二合取是 decided_by 的取严定义展开。不证「门表里真有这三档」，那是运行时状态。
-/
set_option autoImplicit false

theorem F_NPL_17 (r s : SId) :
    ((perm_verdict r = deny ∨ perm_verdict r = ask) ∨ perm_verdict r = allow) ∧
      (perm_conflict r s → decided_by r s = stricter_of (perm_verdict r) (perm_verdict s)) := by
  constructor
  · cases h : perm_verdict r <;> simp [deny, ask, allow]
  · intro _; rfl

#print axioms F_NPL_17
