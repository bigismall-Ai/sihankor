import Mathlib.Topology.MetricSpace.Contracting
import Mathlib.Topology.UniformSpace.Real

/-!
# Analysis.Basic —— 分析档最小模块（可引 mathlib，只进 CI）

制度前提（用户 2026-12-02 同意）：语义分两档——核心档零依赖秒级
（`core/law/axioms/*.lean`），分析档可引 mathlib、只进 CI。本文件属分析档。

import 纪律：只列真正用到的 mathlib 模块，禁 `import Mathlib` 一把梭。
* `Mathlib.Topology.MetricSpace.Contracting` —— Banach 压缩映射不动点定理；
* `Mathlib.Topology.UniformSpace.Real` —— `ℝ` 的完备度量空间实例。

样板定理：把 mathlib 现成的「压缩映射必有唯一不动点」在 `ℝ` 上实例化一次
（`f x = x / 2`），证明本包确实能用。这是 P4 首证的地基。
-/

namespace Analysis

open Set Function
open scoped Topology NNReal

/-- 样板映射：`ℝ` 上除以 2。 -/
noncomputable def halfMap : ℝ → ℝ := fun x => x / 2

/-- `halfMap` 是压缩映射（常数 `1/2`）。 -/
theorem halfMap_lipschitz : LipschitzWith (1 / 2 : ℝ≥0) halfMap := by
  rw [lipschitzWith_iff_dist_le_mul]
  intro x y
  simp only [halfMap, Real.dist_eq]
  have h : |x / 2 - y / 2| = (1 / 2 : ℝ) * |x - y| := by
    rw [show x / 2 - y / 2 = (x - y) / 2 by ring, abs_div,
      show |(2 : ℝ)| = 2 by norm_num]
    ring
  have hK : ((1 / 2 : ℝ≥0) : ℝ) = 1 / 2 := by norm_num
  rw [h, hK]

/-- `halfMap` 满足 `ContractingWith (1/2)`。 -/
theorem halfMap_contractingWith : ContractingWith (1 / 2 : ℝ≥0) halfMap :=
  ⟨by norm_num, halfMap_lipschitz⟩

/-- 样板定理（mathlib Banach 不动点定理的实例化）：
`f x = x / 2` 在 `ℝ` 上有且仅有一个不动点，即 `0`。

证明不走初等算术，而是真接 mathlib 的
`ContractingWith.exists_fixedPoint`（存在）与
`ContractingWith.fixedPoint_unique'`（唯一）——用上 mathlib 才算本包能用。 -/
theorem halfMap_existsUnique_fixedPoint : ∃! x : ℝ, halfMap x = x := by
  obtain ⟨x, hx, -⟩ :=
    halfMap_contractingWith.exists_fixedPoint (0 : ℝ) (edist_ne_top _ _)
  exact ⟨x, hx.eq, fun y hy => halfMap_contractingWith.fixedPoint_unique' hy hx⟩

end Analysis
