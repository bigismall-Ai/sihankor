/-
  GRA-08 三族无环（公式级定理，U1 图／审计／锚批 2026-12-04）。

  公式（core/mathematical-model/tide-transaction.toml）：
    dag(G) ⟺ acyclic(G) ∧ ¬cycle(G_orch) ∧ ¬cycle(G_imp) ∧ ¬cycle(G_prov)
  定义出处：core/law/axioms/models/tide.lean——dag 取「有向无环图＝无环」的自然
  定义；G 按 GRA-01 取三族节点集的并（G := G_imp ++ G_orch ++ G_prov）；
  cycle 由 edge／Reach 独立定义（GRA-06 gloss 读法）。

  证明边界：本条**不是定义平铺**。把 dag 定义成 acyclic 后，右边三个子图无环
  不是白给：cycle 对节点集单调（reach_mono／cycle_mono），而三族节点集都是 G
  的子集（GRA-01 的合成律），故 acyclic G 推出三族都不成环；反方向只取第一合取。
  「三族各自无环，整张图才是 DAG」在本模型里成立的方向是：整图无环 ⇒ 三族无环；
  反过来（三族无环 ⇒ 整图无环）在一般图论下**不成立**（跨族边可在并图上成环），
  而公式右边第一合取已经写了 acyclic(G)，所以不需要它。这是公式自身的写法。
  #print axioms 应为空（零公理）。为把 propext 也挡在门外，子集证明不用
  `List.mem_append`（其 Iff 依赖 propext），改用自洽的 `mem_append_left／right`。
-/
set_option autoImplicit false

theorem F_GRA_08 :
    (dag G ↔ ((acyclic G ∧ ¬ cycle G_orch) ∧ ¬ cycle G_imp) ∧ ¬ cycle G_prov) := by
  constructor
  · intro h
    refine ⟨⟨⟨h, ?_⟩, ?_⟩, ?_⟩
    · exact fun hc => h (cycle_mono (by
        intro x hx
        exact List.mem_append_left G_prov (List.mem_append_right G_imp hx)) hc)
    · exact fun hc => h (cycle_mono (by
        intro x hx
        exact List.mem_append_left G_prov (List.mem_append_left G_orch hx)) hc)
    · exact fun hc => h (cycle_mono (by
        intro x hx
        exact List.mem_append_right (G_imp ++ G_orch) hx) hc)
  · intro h
    exact h.1.1.1

#print axioms F_GRA_08
