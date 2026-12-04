/-
  CTX-23 凡逐出必标类（公式级定理，U2 context 批 2026-12-04）。

  公式（core/mathematical-model/context.toml）：
    dropped(s, t) → labeled(s) ∧ why(s) ∈ dropped_why_closed

  定义出处：core/law/axioms/models/context.lean——逐出登记（Eviction）带 why 标签；
  evictOK 闸要求 why 标签 ∈ dropWhyTags（逐字取 core/law/context-kinds.toml
  [dropped_why].closed 六值，context-kinds@10 面）；evictionsFrom 只留过闸条目；
  labelsFrom／why 都从过闸登记投影；dropped_why_closed 是闭集内容表
  （symbol_map dropped_why_closed → dropped_why_closed 的符号桥，公式里的名字指数据件那个闭集）。

  证明：dropped 给出过闸登记里有本小节条目——labeled 由 mem_map_of_mem 接出；
  why 用 foldr_why_spec 拉到某条命中条目（必是过闸条目），其 why 标签过闸即
  ∈ 闭集，再由 mem_dropWhys_of_tag 把「标签在册」拉成「内容在 dropped_why_closed 内」。故
  「逐出 → 带标类 ∧ why 在闭集」是登记闸的后果；不是「任意集合都成立」——
  公式里的 dropped_why_closed 是数据件那个闭集。模型边界：证的是逐出登记路径，不是运行时装配器
  逐行一致。#print axioms 应为空。
-/
set_option autoImplicit false

theorem F_CTX_23 (s : SContent) (t : Nat) :
    dropped s t → labeled s ∧ why s ∈ dropped_why_closed := by
  intro h
  rcases h with ⟨e, hacc, htag, ht⟩
  constructor
  · unfold labeled labelsFrom
    have hmap := mem_map_of_mem' (fun e : Eviction => e.secTag) hacc
    rwa [htag] at hmap
  · obtain ⟨e', hacc', htag', hval⟩ := why_spec s ⟨e, hacc, htag⟩
    rw [hval]
    have hok : evictOK e' = true := (List.mem_filter.mp hacc').2
    exact mem_dropWhys_of_tag (of_decide_eq_true hok)

#print axioms F_CTX_23
