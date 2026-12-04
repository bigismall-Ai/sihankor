/-
  PGL-04 并集幂等（公式级定理，C-ledger 批 2026-12-04——由模型级升级）。

  公式（core/mathematical-model/ledger.toml）：
    ∀ x . nodup(x) → (union(x, x) = x ∧
                      union(union(x, x), x) = union(x, union(x, x)))

  定义出处：nodup／union 的定义与三条辅理（memB_sound／union_drop_all／
  union_self）住 core/law/axioms/models/ledger.lean，逐条注明签名档与
  py/page_ledger/dag.py 落点。原模型级定理 PageLedger.pgl04_union_idem 的
  证明思路原样保留（先证一般化「第一册页号全在第二册里 ⇒ 并果＝第二册」，
  再取两册同为 x 得自并恒等），只是符号落到了共享定义层。

  证明边界：证的是「按定义层的查重并集展开，两边同义」，不是运行时
  dag.union 的实现（同号异字节抛错是错误路径，不在本定理取值面内）。
  #print axioms 见文末（零新公理）。
-/
set_option autoImplicit false

theorem F_PGL_04 (x : List SId) :
    nodup x → union x x = x ∧ union (union x x) x = union x (union x x) := by
  intro h
  have hid : union x x = x := union_self x h
  exact ⟨hid, by rw [hid, hid]⟩

#print axioms F_PGL_04
