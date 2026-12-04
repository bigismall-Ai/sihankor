/-
  EVC-04 回测律：字段绑定版定义式＋原式反例（V1 批，2026-12-04）。

  X2 按意图把原式判为 definitional；本批复算发现 formula_link 的同 AST 类型是：
    (v : SId) (post frozen_expectation : SContent) →
      verdict_of v = compare post frozen_expectation
  其中 post／frozen_expectation 是与 v 独立的全称参数。因此“verdict_of 定义为 compare”
  只能证字段绑定版，不能证原式；原式登记 assumed。

  本件给出两条可机器核验的结论：
    1. EVC_04_definitional：字段绑定版只读 backtestOf v 自己的后测值与冻结预期；
    2. EVC_04_generated_counterexample：固定 v=0，换两个不同预期即使 compare 变值，
       原式要求同一个 verdict_of 0 同时等于两个不同判值，故不成立。
  两条都不是公式级证书；#print axioms 只作零公理检查。
-/
set_option autoImplicit false

theorem EVC_04_definitional (v : SId) :
    verdict_of v = compare (backtestOf v).post (backtestOf v).frozenExpectation := rfl

#print axioms EVC_04_definitional

theorem EVC_04_generated_counterexample :
    ¬ (∀ (v : SId) (post frozen_expectation : SContent),
        verdict_of v = compare post frozen_expectation) := by
  intro h
  have h0 := h 0 (backtestOf 0).post (backtestOf 0).frozenExpectation
  have h1 := h 0 (backtestOf 0).post (backtestOf 1).frozenExpectation
  change SVerdict.pass = SVerdict.pass at h0
  change SVerdict.pass = SVerdict.fail at h1
  cases h1

#print axioms EVC_04_generated_counterexample
