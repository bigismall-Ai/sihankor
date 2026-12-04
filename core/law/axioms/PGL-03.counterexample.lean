/-
  PGL-03 反例：公式缺 `acyclic(Pg)` 前提（C-ledger 批 2026-12-04）。

  T0 侦察 §2.4 点名：原式第三个合取是 `¬ancestor(p, p)`；若 `ancestor` 按
  `parents` 边的传递闭包定义，**无环性**是它的必要前提，而公式原文没有写
  `acyclic(Pg)`。本文件给一个具体反例，证明「不补前提就证不出来」不是口味
  问题，而是公式在自然读法下为假。

  模型（最小自环）：取两页为一页 p＝0，parents(0)＝[0]（自己是自己的父）。
  于是 ancestor(0,0) 按一步可达成立，`¬ancestor(0,0)` 为假；PGL-03 的第三个
  合取因此为假，整个蕴含式在 p∈Pg 时失败。这不是「找不到证明」，是反例。

  为什么不在 PGL-03 的定理里直接补 `acyclic(Pg)`：补前提＝改公式，属方向类
  （本批不自行改条文）。故 PGL-03 登记为 assumed 并点名缺前提，条件版待人签。
-/

/-- 沿 `par` 边可达（一步或传递；与 py/page_ledger/dag.py:92 ancestors 同构，
    但这里把「图」显式参数化，便于给出反例）。 -/
inductive AncestorOf (par : Nat → List Nat) : Nat → Nat → Prop where
  | step (a b : Nat) (h : a ∈ par b) : AncestorOf par a b
  | trans (a b c : Nat) (h1 : AncestorOf par a b) (h2 : AncestorOf par b c) :
      AncestorOf par a c

/-- 自环页：p∈parents(p) ⇒ ancestor(p,p)。 -/
theorem self_loop_is_self_ancestor :
    AncestorOf (fun _ => [0]) 0 0 :=
  AncestorOf.step 0 0 (by simp)

/-- 反例主句：存在「父都在 Pg 里」的账，使 ¬ancestor(p,p) 为假——
    即 PGL-03 的第三个合取在自然传递闭包读法下不成立。 -/
theorem pgl03_counterexample :
    ∃ (par : Nat → List Nat) (Pg : List Nat) (p : Nat),
      p ∈ Pg ∧ p ∈ par p ∧ AncestorOf par p p :=
  ⟨fun _ => [0], [0], 0, by simp, by simp, self_loop_is_self_ancestor⟩

/-- 同一句话的否定形：不存在「对任意账都 ¬ancestor(p,p)」的定理。 -/
theorem pgl03_irreflexivity_not_free :
    ¬ (∀ (par : Nat → List Nat) (Pg : List Nat) (p : Nat),
        p ∈ Pg → ¬ AncestorOf par p p) := by
  intro h
  exact h (fun _ => [0]) [0] 0 (by simp) self_loop_is_self_ancestor

#print axioms self_loop_is_self_ancestor
#print axioms pgl03_counterexample
#print axioms pgl03_irreflexivity_not_free
