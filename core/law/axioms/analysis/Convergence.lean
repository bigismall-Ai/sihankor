/-
================================================================================
Convergence.lean — 压缩迭代的收敛率（带 ε–N）：Lean 4 + mathlib 机器检查证明
================================================================================

档位：分析档（analysis tier）。住 core/law/axioms/analysis/，可引 mathlib，只进 CI，
不进运行时（承 core/law/rulings/lean-semantic-tier.md §二③ 与 lean-gate §一）。

证了什么（大白话，逻辑符号对照：∀ 对所有／∃ 存在／≤ 小于等于／< 严格小于／
^[n] 迭代 n 次）：

  设 (X, d) 是完备度量空间（非空），T : X → X 是压缩映射，压缩常数 0 ≤ λ < 1
  （形式化为 mathlib 的 `ContractingWith λ T`：λ < 1 且 T 是 λ-Lipschitz）。设
  x* 是 T 的唯一不动点（mathlib 的 `ContractingWith.fixedPoint`）。则：

   定理 1（收敛率·先验界）：对一切 x 与 n，
       d (T^[n] x) x* ≤ λ^n · d x x*。
     这是「几何收敛」的定量版：第 n 步的误差不超过初始误差乘 λ 的 n 次方。

   定理 2（唯一不动点）：存在唯一的 x* 使 T x* = x*。

   定理 3（ε–N 形式）：对一切 ε > 0，存在 N，使一切 n ≥ N 都有
       d (T^[n] x) x* < ε。
     即迭代序列按距离收敛到不动点。

   实例化（ℝ 上 T x = x/2，λ = 1/2，x* = 0，d x 0 = |x|）：

   定理 4（精确迭代式）：(T^[n]) x = x / 2^n。

   定理 5（精确收敛率）：d ((T^[n]) x) 0 = |x| / 2^n
     —— 定理 1 的等号实例，误差恰是 λ^n·|x|。

   定理 6（显式 N）：N := ⌈|x| / ε⌉ + 1 就够：
     对一切 n ≥ N 有 |x| / 2^n < ε，从而 d ((T^[n]) x) 0 < ε。
     证明只用两条算术事实：2^n > n（`Nat.lt_two_pow_self`）与
     ⌈|x|/ε⌉ ≥ |x|/ε（`Nat.le_ceil`）。

口径与用法：

  * 本文件不重证 Banach 不动点定理，全部复用 mathlib 现成件：
    `ContractingWith`（定义）、`ContractingWith.fixedPoint`（不动点）、
    `ContractingWith.fixedPoint_isFixedPt`、`ContractingWith.fixedPoint_unique'`
    （唯一性）、`ContractingWith.tendsto_iterate_fixedPoint`（收敛）、
    `LipschitzWith.iterate`（迭代仍 Lipschitz）、`IsFixedPt.iterate`（不动点迭代不变）、
    `Metric.tendsto_atTop`（ε–N 展开）。
  * 定理 1 的 `dist x x*` 口径（初始误差）比 mathlib 自带
    `apriori_dist_iterate_fixedPoint_le`（用 `dist x (f x)` 作初值）更紧——
    由「x* 是不动点 + 迭代保 Lipschitz」直接得出，不是重证收敛性本身。

假设（升格或引用时必照抄）：

  * `X` 完备（`CompleteSpace X`）、非空（`Nonempty X`）、度量空间（`MetricSpace X`）；
  * `ContractingWith λ T` 已内含 `λ < 1` 与 `0 ≤ λ`（`λ : ℝ≥0`）；
  * 定理 6 的显式 N 依赖 `x` 与 `ε`，且要求 `ε > 0`；`x = 0` 时 N = 1 平凡成立。

校验命令（单命令直跑，工作目录 lean/analysis）：

    cd lean/analysis && lake env lean ../../core/law/axioms/analysis/Convergence.lean

通过标准：退出码 0、无 error；文件末尾 `#print axioms` 的 info 输出属正常
（列举每条定理依赖的公理，供 P1-A 采集器解析）。

边界：

  * 本条只覆盖「压缩映射迭代」这一支；不覆盖非压缩（如仅非扩张）、也不覆盖
    Newton 型超线性收敛——那些要另立条文、另引 mathlib 件。
  * 显式 N 是充分不必要（用 2^n > n 的粗界）；更紧的 N 可由 `Nat.log2` 给出，
    本证明不追求最优常数，只追求「N 可写出来且机器可验」。
  * 分析档只进 CI：本文件不得被核心档（core/law/axioms/*.lean）import，
    亦不得被任何运行时路径调用（lean/analysis/check_isolation.py 机械扫）。
================================================================================
-/

import Basic

import Mathlib.Topology.MetricSpace.Contracting
import Mathlib.Topology.UniformSpace.Real

namespace Analysis

open Set Function
open scoped Topology NNReal

variable {X : Type*} [MetricSpace X] [CompleteSpace X] [Nonempty X]
variable {K : ℝ≥0} {T : X → X}

/-! ## 定理 1：压缩迭代的先验收敛率 `d (T^[n] x) x* ≤ λ^n · d x x*` -/

/-- 压缩映射迭代的几何收敛率：初始误差按 `λ^n` 衰减。 -/
theorem dist_iterate_fixedPoint_le (hT : ContractingWith K T) (x : X) (n : ℕ) :
    dist (T^[n] x) (hT.fixedPoint T) ≤ (K : ℝ) ^ n * dist x (hT.fixedPoint T) := by
  have hfix : T^[n] (hT.fixedPoint T) = hT.fixedPoint T :=
    (hT.fixedPoint_isFixedPt.iterate n).eq
  calc
    dist (T^[n] x) (hT.fixedPoint T)
        = dist (T^[n] x) (T^[n] (hT.fixedPoint T)) := by rw [hfix]
    _ ≤ (K : ℝ) ^ n * dist x (hT.fixedPoint T) := by
        simpa only [NNReal.coe_pow] using
          (hT.toLipschitzWith.iterate n).dist_le_mul x (hT.fixedPoint T)

#print axioms Analysis.dist_iterate_fixedPoint_le

/-! ## 定理 2：唯一不动点 -/

/-- 完备非空度量空间上的压缩映射有且仅有一个不动点。 -/
theorem existsUnique_fixedPoint (hT : ContractingWith K T) : ∃! y : X, T y = y :=
  ⟨hT.fixedPoint T, hT.fixedPoint_isFixedPt,
    fun _ hy => hT.fixedPoint_unique' hy hT.fixedPoint_isFixedPt⟩

#print axioms Analysis.existsUnique_fixedPoint

/-! ## 定理 3：ε–N 形式（收敛的展开） -/

/-- ε–N 形式：对任意 `ε > 0`，存在 `N`，使一切 `n ≥ N` 的迭代点都落在
不动点的 `ε`-邻域内。 -/
theorem exists_nat_dist_iterate_fixedPoint_lt (hT : ContractingWith K T) (x : X)
    {ε : ℝ} (hε : 0 < ε) :
    ∃ N : ℕ, ∀ n ≥ N, dist (T^[n] x) (hT.fixedPoint T) < ε :=
  Metric.tendsto_atTop.1 (hT.tendsto_iterate_fixedPoint x) ε hε

#print axioms Analysis.exists_nat_dist_iterate_fixedPoint_lt

/-! ## 实例化：`ℝ` 上 `T x = x/2`（`λ = 1/2`，`x* = 0`） -/

/-- `halfMap` 的 n 次迭代恰是除以 `2^n`。 -/
theorem halfMap_iterate (x : ℝ) (n : ℕ) : (halfMap^[n]) x = x / 2 ^ n := by
  induction n with
  | zero => simp
  | succ n ih =>
      rw [iterate_succ_apply', ih]
      simp only [halfMap]
      rw [div_div, ← pow_succ]

#print axioms Analysis.halfMap_iterate

/-- 精确收敛率：`halfMap` 的迭代点到 `0` 的距离恰为 `|x| / 2^n`。 -/
theorem halfMap_rate (x : ℝ) (n : ℕ) :
    dist ((halfMap^[n]) x) (0 : ℝ) = |x| / 2 ^ n := by
  rw [halfMap_iterate, Real.dist_eq, sub_zero, abs_div]
  rw [abs_of_nonneg (by positivity : (0 : ℝ) ≤ (2 : ℝ) ^ n)]

#print axioms Analysis.halfMap_rate

/-- 显式 N：取 `N = ⌈|x|/ε⌉ + 1`，则一切 `n ≥ N` 有 `|x| / 2^n < ε`。 -/
theorem halfMap_epsN_explicit (x : ℝ) {ε : ℝ} (hε : 0 < ε) :
    ∃ N : ℕ, ∀ n ≥ N, |x| / 2 ^ n < ε := by
  refine ⟨Nat.ceil (|x| / ε) + 1, fun n hn => ?_⟩
  have hpow : (0 : ℝ) < (2 : ℝ) ^ n := by positivity
  have hceil : |x| / ε ≤ (Nat.ceil (|x| / ε) : ℝ) := Nat.le_ceil _
  have hle : (Nat.ceil (|x| / ε) : ℝ) ≤ (n : ℝ) := by
    exact_mod_cast Nat.le_of_succ_le hn
  have hn_lt : (n : ℝ) < (2 : ℝ) ^ n := by
    exact_mod_cast (Nat.lt_two_pow_self (n := n))
  have hlt : |x| / ε < (2 : ℝ) ^ n := lt_of_le_of_lt (hceil.trans hle) hn_lt
  rw [div_lt_iff₀ hpow]
  have := (div_lt_iff₀ hε).1 hlt
  linarith

#print axioms Analysis.halfMap_epsN_explicit

/-- 显式 N 的 `dist` 版本：`N = ⌈|x|/ε⌉ + 1` 保证迭代误差小于 `ε`。 -/
theorem halfMap_epsN (x : ℝ) {ε : ℝ} (hε : 0 < ε) :
    ∃ N : ℕ, ∀ n ≥ N, dist ((halfMap^[n]) x) (0 : ℝ) < ε := by
  obtain ⟨N, hN⟩ := halfMap_epsN_explicit x hε
  exact ⟨N, fun n hn => by rw [halfMap_rate]; exact hN n hn⟩

#print axioms Analysis.halfMap_epsN

end Analysis
