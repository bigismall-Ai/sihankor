/-
  PGL-03 因果闭合（公式级定理，S2 PGL-03 真证批 2026-12-04）。

  公式（core/mathematical-model/ledger.toml）：
    ∀ p . p ∈ Pg →
      ((count(parents(p)) = 0 ⟺ genesis(p)) ∧
        parents(p) ⊆ Pg ∧ ¬ancestor(p, p))

  定义出处：Pg／parents／genesis／ancestor／count 全部落在
  core/law/axioms/models/ledger.lean 的写入路径模型上：账本从创世页 L.origin
  开始，每次追加一页必须过 stepOK 闸（页号不曾在册、父集非空、每个父都已在册
  且创建序号严格更小）；run L 把闸折到申请串上；ancestor 是父关系的传递闭包。
  Pg／parents／ancestor／genesis 由 opaque ledgerModel 这一个账本导出（公式里
  它们是 0 元符号，指「那个账本」）。

  证明思路（主定理 writepath_closed，对任意 Ledger L 成立）：
    · count(parents(p)) = 0 ⟺ genesis(p)：
        → 在册页父集为空 ⇒ 该页的登记项就是创世页（GenesisOnlyEmpty 不变式，
          由「追加闸要求父集非空」保下来）；
        ← 创世页的登记项父集为空（OriginEmpty 不变式，由「页号不曾在册」挡住
          第二次登记创世页）。
    · parents(p) ⊆ Pg：追加闸要求每个父都已在册（ParentsInScope 不变式），
      而在册集合只增不减。
    · ¬ancestor(p,p)：主定理。追加闸要求父的创建序号严格小于子（Ranked 不变式），
      ancestor 沿父边归纳即得 seqV 严格递增（anc_rank），故自达要求
      p.seqV < p.seqV，不可能。

  诚实边界（必读）：
    · 本定理证的是「按上述写入路径构造出来的账本」页页有父、父都在册、无环；
      **不是**「任意页集合都无环」。任意父关系（例如自环页）的反例仍成立，
      见 core/law/axioms/PGL-03.counterexample.lean。
    · Pg 是 0 元符号，本模型把它落在 opaque ledgerModel（一个写入路径账本）上；
      结论是模型内成立——意义在于把「无环」从假设/前提变成构造（闸）的后果：
      追加路径根本不给环留入口，而不是先假设账本无环再谈其它。
    · 零 axiom 引入无环性，零 sorry；#print axioms 只应列 propext（核心列表引理
      带来的标准公理，不是数学假设）。
-/
set_option autoImplicit false

theorem F_PGL_03 (p : SId) :
    p ∈ Pg →
      ((count (parents p) = 0 ↔ genesis p) ∧
        (∀ q : SId, q ∈ parents p → q ∈ Pg)) ∧
        ¬ ancestor p p := by
  intro hp
  exact writepath_closed ledgerModel p hp

#print axioms F_PGL_03
