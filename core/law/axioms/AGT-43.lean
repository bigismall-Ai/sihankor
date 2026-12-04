/-
  AGT-43 决策双向包含冗余（公式级定理，U3 agent-runtime 批 2026-12-04）。

  公式（core/mathematical-model/agent-runtime.toml）：
    decision.redundant(d1,d2) ⟺
      decision.subsumes(d1,d2) ∧ decision.subsumes(d2,d1)
  定义出处：decision.subsumes 按 AGT-44 原文定义（同作用域＋右前决包于左前决＋
  左效果包于右效果）；decision.redundant 独立定义为「同作用域＋前决集合按成员
  关系相等＋效果集合按成员关系相等」（集合相等取外延读法 ∀ x, x∈A ↔ x∈B）。
  见 core/law/axioms/models/agent-runtime.lean。

  证明边界：**本条不是 Iff.rfl**——redundant 的定义面（外延相等）与公式右端
  （两条单向收纳的合取）不是同一句；定理证明「双向收纳 ⟺ 外延相等」，两个方向
  都要（单向不够），这正是 gloss「单向收纳不算」的形式化。集合用 List 表记，
  故不把「列表逐位相等」误当集合相等（[a] 与 [a,a] 成员相同而列表不同；
  本模型按成员关系读，避免该反例）。
  #print axioms 为空（零公理；证明只用合取／蕴含／iff 的交换与拆分）。
-/
set_option autoImplicit false

theorem F_AGT_43 (d1 d2 : SId) :
    decision.redundant d1 d2 ↔
      decision.subsumes d1 d2 ∧ decision.subsumes d2 d1 := by
  constructor
  · rintro ⟨hsc, hpre, heff⟩
    refine ⟨⟨hsc, ?_, ?_⟩, ⟨hsc.symm, ?_, ?_⟩⟩
    · intro p hp; exact (hpre p).mpr hp
    · intro e he; exact (heff e).mp he
    · intro p hp; exact (hpre p).mp hp
    · intro e he; exact (heff e).mpr he
  · rintro ⟨⟨hsc1, hpre1, heff1⟩, ⟨_hsc2, hpre2, heff2⟩⟩
    refine ⟨hsc1, ?_, ?_⟩
    · intro p; constructor
      · intro hp; exact hpre2 p hp
      · intro hp; exact hpre1 p hp
    · intro e; constructor
      · intro he; exact heff1 e he
      · intro he; exact heff2 e he

#print axioms F_AGT_43
