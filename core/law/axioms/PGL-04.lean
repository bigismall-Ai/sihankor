/-
================================================================================
PGL-04.lean — 并集幂等：Lean 4 机器检查证明（核心档，零 import）
================================================================================

对应公式：core/mathematical-model/ledger.toml

    fact_id    = "PGL-04"
    expression = "∀ x . nodup(x) → (union(x, x) = x ∧
                  union(union(x, x), x) = union(x, union(x, x)))"
    口径       = 账并账幂等：并过再并还是原册。

结论先行（大白话）：

  本文件证明：一份无重复页号的规范形账册，自己跟自己并、先并哪边再并哪边，
  得到的都还是原来那册——并集不增不删。

形式化口径（为什么这样写，逐字交代）：

  * 原句里的 `union` 是「按页号并集」：同号（内容同）去重、异字节同号在执法面
    拒绝（py/page_ledger/dag.py union 的抛错面）。本文件保留原句的 `Nodup`
    前提以与公式逐字对表；核心辅理（自并恒等）实际对任意账册成立（去重把
    重复页也吞掉），比公式更强——按 TID-06 先例如实声明，不虚张也不冒领。
  * `uunion` 逐元素「查重后并入」：第一册的每个页号若已在并果里就丢，否则并进去
    （与 dag.union 的按号去重同构）；页号等词用 DecidableEq 判（等词合法，不是
    自由 BEq——免掉无法律性实例下的自反性坑）。
  * 证法两步（一般化归纳）：先证「第一册的页号全在第二册里 ⇒ 并果＝第二册」
    （drop_all），再取两册同为 s 得自并恒等；主定理的两个合取支由幂等逐字改写
    同落回 s。
  * 「同号异字节即拒」是错误路径（抛 PageLedgerError），不是可证正命题，
    不在本定理取值面内——照 TID-06 先例如实声明边界。

依赖与校验：仅 Lean 4 核心库（Init），零 import、不用 mathlib、不用 lake。
    校验命令（单命令直跑，不落盘产物）：  lean core/law/axioms/PGL-04.lean
    通过标准：退出码 0、无 error（末尾 #print axioms 的 info 输出属正常）。
================================================================================
-/

namespace PageLedger

/-- 规范形（无重复元素）的列表谓词：头不在尾里，尾也规范。 -/
def Nodup : List α → Prop
  | [] => True
  | x :: xs => x ∉ xs ∧ Nodup xs

/-- 页号在册的布尔判定（DecidableEq 判等，非自由 BEq）。 -/
def memB [DecidableEq α] (x : α) : List α → Bool
  | [] => false
  | y :: ys => if x = y then true else memB x ys

/-- 按页号查重并集：第一册逐个页号查重后并入第二册（已在并果里就丢）。 -/
def uunion [DecidableEq α] : List α → List α → List α
  | [], ys => ys
  | x :: xs, ys =>
      let r := uunion xs ys
      if memB x r then r else x :: r

/-- 辅理一（memB 合声）：页号在册则查真——成员判定不漏。 -/
theorem memB_sound [DecidableEq α] (s : List α) (z : α) (h : z ∈ s) :
    memB z s = true := by
  induction s with
  | nil => cases h
  | cons y tl ih =>
      simp only [memB]
      by_cases hzy : z = y
      · simp [hzy]
      · have hin : z ∈ tl := by
            rcases List.mem_cons.mp h with heq | hin'
            · exact absurd heq hzy
            · exact hin'
        simp [hzy, ih hin]

/-- 辅理二（一般化）：第一册的页号全在第二册里 ⇒ 并果＝第二册（去重不增删）。 -/
theorem uunion_drop_all [DecidableEq α] (xs ys : List α)
    (h : ∀ z, z ∈ xs → memB z ys = true) : uunion xs ys = ys := by
  induction xs with
  | nil => rfl
  | cons x tl ih =>
      simp only [uunion]
      have htl : uunion tl ys = ys := ih (fun z hz => h z (List.mem_cons_of_mem _ hz))
      have hx : memB x (uunion tl ys) = true := by
          rw [htl]; exact h x List.mem_cons_self
      rw [hx, htl]; rfl

/-- 辅理三：自并恒等——账册自己并自己，一页不增一页不丢（保留 Nodup 前提
    以与公式逐字对表；本辅理实际对任意账册成立，比公式更强）。 -/
theorem uunion_self [DecidableEq α] (s : List α) (_h : Nodup s) :
    uunion s s = s := by
  -- s 的每个页号都在 s 里，直接吃一般化辅理二。
  refine uunion_drop_all s s (fun z hz => ?_)
  exact memB_sound s z hz

/-- PGL-04（主定理）：并集幂等——规范形账册自并恒等，且两种结合次序同果。

    式子里的 `union(union(x,x),x)` 与 `union(x,union(x,x))` 由幂等一步改写
    都落回 `x`，故合取两支同证。 -/
theorem pgl04_union_idem [DecidableEq α] (s : List α) (h : Nodup s) :
    uunion s s = s ∧ uunion (uunion s s) s = uunion s (uunion s s) := by
  have hid := uunion_self s h
  refine ⟨hid, ?_⟩
  rw [hid, hid]

#print axioms PageLedger.pgl04_union_idem

end PageLedger
