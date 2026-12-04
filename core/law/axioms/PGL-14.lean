/-
  PGL-14 检查点单调（公式级定理，C-ledger 批 2026-12-04）。

  公式（core/mathematical-model/ledger.toml）：
    (checkpoint_red(Pg) ⟺ ((∃ c1 . ∃ c2 . ckhead(c1) ∧ ckhead(c2) ∧ c1 ≠ c2)
      ∨ (∃ p . p ∈ Pg ∧ ¬control_page(p) ∧
          ¬(∃ c . ckpt(c) ∧ ckhead(c) ∧ ancestor(p, c)))))

  定义出处：checkpoint_red 的定义就是这条公式本身（定义式定理）。该定义逐字
  对应 py/page_ledger/checkpoint.py 的两条现算：verify_monotonic（:102，
  检查点头分叉）与 uncovered（:110，非控制页未被任一检查点头祖先覆盖）。
  ckhead／ckpt／control_page 见 models/ledger.lean 各 def 头部；ancestor 是
  不透明关系（本批不建页图，见定义层头注）。

  证明边界：证的是「按本模型 def 展开，两边同义」——把两处运行时判据合成的
  红面钉到公式上，不证祖先闭包算法本身。#print axioms 应为空。
-/
set_option autoImplicit false

theorem F_PGL_14 :
    checkpoint_red Pg ↔
      (∃ c1 : SId, ∃ c2 : SId, (ckhead c1 ∧ ckhead c2) ∧ c1 ≠ c2) ∨
      (∃ p : SId, (p ∈ Pg ∧ ¬ control_page p) ∧
        ¬ (∃ c : SId, (ckpt c ∧ ckhead c) ∧ ancestor p c)) := Iff.rfl

#print axioms F_PGL_14
