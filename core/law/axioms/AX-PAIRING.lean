/-
================================================================================
AX-PAIRING.lean — 拓扑一趟重算的收敛性：Lean 4 机器检查证明（阶段二·体检三）
================================================================================

对应公理：core/law/axioms/AX-PAIRING.toml
    axiom_id = "AX-PAIRING"
    statement = "∀ m . flow(m) = 1 ⟺ ebb(m) = 1"

【档位声明（如实）】AX-PAIRING 本体候定未证：息消配对是运行时账本性质，
按 axiom-upgrade 分诊「需运行时不变量（候组件层运行时）」，本文件不证它。
本文件证的是**服务公式 THM-01 的附加定理**：

  THM-01（core/mathematical-model/tide-transaction.toml）：
    dag(G) → count(flow.all) + count(ebb.all) = 2 * count(edge.all(G)) ∧ recompute(u) ≤ 1

  此处证其「一趟重算」半句的规格性质（DAG 上拓扑一趟终止、每点恰算
  一次、第二趟不动）：
  1. sweep_ge：一趟扫描只动前 n 个下标（拓扑序重算只覆盖波及闭包）。
  2. sweep_stable：一趟扫过后，前 n 点的值都已是「本趟环境的重算值」
     ——每点在其下标处恰算一次（结构递归逐点一个 upd）。
  3. sweep_idempotent【主定理·服务 THM-01 的 recompute(u) ≤ 1】：第二趟
     不再改变任何值——「各走一趟就到头，不会停不下来」（terminating
     fixpoint after one pass）。

【模型（与 tide 的对应）】
  - DAG 性以「拓扑编号使边严格降标」编码：hlocal＝节点 i 只读下标 < i
    的环境值（上游先于下游），对应 tide 的 topo(affected) 顺序；dag(G)
    前提即「存在这样的编号」。
  - step ≅ recompute（deterministic：同环境同值）；sweep ≅ tide 的息段
    （按拓扑序逐点重算）。终止性由结构递归（Nat 上的 n）承载。
  - 「每点恰算一次」的结构面：sweep 每个下标恰一次 upd；定理面给的是
    更强的「第二趟不动」。

依赖与校验：仅 Lean 4 核心库（Init），零 import、不用 mathlib、不用 lake。
    校验命令：lean core/law/axioms/AX-PAIRING.lean
    通过标准：退出码 0、无 error（#print axioms 应零公理依赖）。
================================================================================
-/

section Sweep
variable {V : Type} (step : Nat → (Nat → V) → V)

/-- 局部性＝DAG 性（拓扑编号使边严格降标）：节点 i 只读下标 < i 的值。
    （作为定理的显式假设传递。） -/
def LocalStep : Prop :=
  ∀ (i : Nat) (e1 e2 : Nat → V), (∀ j < i, e1 j = e2 j) → step i e1 = step i e2

/-- 环境按点更新。 -/
def upd (env : Nat → V) (k : Nat) (v : V) : Nat → V :=
  fun j => if j = k then v else env j

theorem upd_self (env : Nat → V) (k : Nat) (v : V) : upd env k v k = v := by
  simp [upd]

theorem upd_ne {env : Nat → V} {k : Nat} {v : V} {j : Nat} (h : j ≠ k) :
    upd env k v j = env j := by
  simp [upd, h]

/-- 一趟扫描：按拓扑序（下标序）逐点重算前 n 点；每点恰一次 upd。 -/
def sweep : Nat → (Nat → V) → (Nat → V)
  | 0, env => env
  | n+1, env =>
      let sub := sweep n env
      upd sub n (step n sub)

/-- 扫描只动前 n 点：下标 ≥ n 处环境原样（波及闭包之外不动）。 -/
theorem sweep_ge : ∀ (n : Nat) (env : Nat → V) (j : Nat), n ≤ j →
    sweep step n env j = env j := by
  intro n
  induction n with
  | zero => intro env j _; rfl
  | succ n ih =>
      intro env j hj
      simp only [sweep]
      rw [upd_ne (by omega)]
      exact ih env j (by omega)

/-- 一趟扫过后，前 n 点的值都已是「本趟环境的重算值」。 -/
theorem sweep_stable (hlocal : LocalStep step) : ∀ (n : Nat) (env : Nat → V) (i : Nat), i < n →
    sweep step n env i = step i (sweep step n env) := by
  intro n
  induction n with
  | zero => intro env i hi; exact absurd hi (by omega)
  | succ n ih =>
      intro env i hi
      simp only [sweep]
      by_cases hij : i = n
      · rw [hij]
        rw [upd_self]
        have hagree : ∀ j < n, sweep step n env j
            = upd (sweep step n env) n (step n (sweep step n env)) j := by
          intro j hj
          rw [upd_ne (by omega)]
        exact hlocal n _ _ hagree
      · rw [upd_ne (by omega), ih env i (by omega)]
        exact (hlocal i _ _ (by
          intro j hj
          rw [upd_ne (by omega : j ≠ n)])).symm

/-- 有界强归纳：两环境在前 m 点各自稳定（值＝自身环境上的重算值）
    则前 m 点逐点一致——确定性重算下局部不动点唯一。 -/
theorem stable_agree (hlocal : LocalStep step) : ∀ (m : Nat) (X Y : Nat → V),
    (∀ i < m, X i = step i X) → (∀ i < m, Y i = step i Y) →
    ∀ i, i < m → X i = Y i := by
  intro m
  induction m with
  | zero => intro X Y _ _ i hi; exact absurd hi (by omega)
  | succ m ih =>
      intro X Y hX hY i hi
      have hsub : ∀ j, j < m → X j = Y j :=
        ih X Y (fun k hk => hX k (by omega)) (fun k hk => hY k (by omega))
      rw [hX i hi, hY i hi]
      exact hlocal i X Y (fun j hj => hsub j (by omega))

/-- 主定理（服务 THM-01 的 recompute(u) ≤ 1）：第二趟不动——
    一趟拓扑重算后已达不动点，再跑一趟不改变任何值。 -/
theorem sweep_idempotent (hlocal : LocalStep step) : ∀ (n : Nat) (env : Nat → V),
    sweep step n (sweep step n env) = sweep step n env := by
  intro n env
  funext j
  by_cases hj : j < n
  · rw [sweep_stable step hlocal n (sweep step n env) j hj,
        sweep_stable step hlocal n env j hj]
    refine hlocal j _ _ ?_
    intro k hk
    exact stable_agree step hlocal n _ _
      (fun i hi => sweep_stable step hlocal n (sweep step n env) i hi)
      (fun i hi => sweep_stable step hlocal n env i hi)
      k (by omega)
  · rw [sweep_ge step n (sweep step n env) j (by omega)]

end Sweep

/-! ## 公理依赖清单（证书用：应零公理依赖） -/

#print axioms sweep_ge
#print axioms sweep_stable
#print axioms sweep_idempotent
