/-
================================================================================
AX-REP.lean — 表示层闭包与拼装反例：Lean 4 机器检查证明（阶段二·体检一）
================================================================================

对应公理：core/law/axioms/AX-REP.toml
    axiom_id = "AX-REP"
    statement = "∀ i . ∀ j . Rep(i) ∧ Rep(j) → Rep(after(i, j))"

【证了什么】
  1. 闭包性（rep_closure）：Rep 按生成元归纳定义（ONT-09 的换形／投影／
     归一三元生成元＋AX-REP 闭包条款），「可逆换形拼可逆换形仍是 Rep」
     ——闭包半句是归纳定义的直接推论（归纳即闭包）。
  2. 生成元见证（rep_convAC／rep_projAB）：换形（对换 a↔c，自逆）与投影
     （a、b 塌到 a）各是一条 Rep。
  3. 拼装反例（mixed_not_invertible／mixed_not_idempotent）：convert 拼
     project 的复合**既不可逆也不幂等**——「可逆的换形拼不可逆的投影，
     组合态不必然继承任何一律」的机器检查反例，对应 layer-split 裁定
     「拼装封闭是立法选择，不是推导结论」：闭包条款（拼起来仍是 Rep）
     能成立，但拼起来的算子不再保证任何生成元律。

【与法源的对应】
  - Rep ≅ ONT-09＋AX-REP 的归纳定义：conv（convert，可逆换形）／
    proj（project／normalize，幂等投影）／comp（after(f, g)＝先 g 后 f）。
  - Invertible ≅ ONT-06 的撤销键口径（∃ j . after(j, i) = id，单向左逆）。
  - Idempotent ≅ ONT-07 口径（after(i, i) = i，投一次＝投两次）。
  - 反例论域取三元集 X3（最小非平凡论域：塌缩需要两个点、对换需要三个）。

依赖与校验：仅 Lean 4 核心库（Init），零 import、不用 mathlib、不用 lake。
    校验命令：lean core/law/axioms/AX-REP.lean
    通过标准：退出码 0、无 error（#print axioms 应零公理依赖）。
================================================================================
-/

/-- ONT-06 口径的可逆：有撤销键（左逆）。 -/
def Invertible {X : Type} (f : X → X) : Prop := ∃ j : X → X, ∀ x, j (f x) = x

/-- ONT-07 口径的幂等：投一次＝投两次。 -/
def Idempotent {X : Type} (f : X → X) : Prop := ∀ x, f (f x) = f x

/-- 表示层算子：ONT-09 生成元＋AX-REP 闭包的归纳定义。 -/
inductive Rep {X : Type} : (X → X) → Prop
  | conv (f : X → X) (h : Invertible f) : Rep f
  | proj (f : X → X) (h : Idempotent f) : Rep f
  | comp {f g : X → X} (hf : Rep f) (hg : Rep g) : Rep (fun x => f (g x))

/-- 闭包半句（AX-REP 本体）：两条 Rep 拼起来仍是 Rep——归纳定义的直接推论。 -/
theorem rep_closure {X : Type} {f g : X → X} (hf : Rep f) (hg : Rep g) :
    Rep (fun x => f (g x)) :=
  Rep.comp hf hg

/-- after(f, g)＝先 g 后 f（与法源符号约定同构：layer-boundary 头注）。 -/
def after {X : Type} (f g : X → X) : X → X := fun x => f (g x)

/-! ## 反例论域与两个生成元见证 -/

/-- 三元论域：塌缩需要两个点、对换需要三个，是最小非平凡舞台。 -/
inductive X3 where
  | a | b | c

/-- 投影生成元：a、b 塌到 a，c 保持（不可逆的幂等投影）。 -/
def projAB : X3 → X3
  | .a => .a
  | .b => .a
  | .c => .c

/-- 换形生成元：a↔c 对换、b 保持（自逆的可逆换形）。 -/
def convAC : X3 → X3
  | .a => .c
  | .b => .b
  | .c => .a

theorem projAB_idempotent : Idempotent projAB := by
  intro x
  cases x <;> rfl

theorem convAC_invertible : Invertible convAC :=
  ⟨convAC, by intro x; cases x <;> rfl⟩

theorem rep_projAB : Rep projAB := Rep.proj projAB projAB_idempotent

theorem rep_convAC : Rep convAC := Rep.conv convAC convAC_invertible

/-! ## 拼装反例：convert 拼 project，两律俱失（对应 layer-split 裁定）
    混合算子 after convAC projAB 的行为：a→c、b→c（塌缩仍在）、c→a。 -/

/-- 反例一：混合算子不可逆——a、b 同映到 c，撤销键无法两全。 -/
theorem mixed_not_invertible : ¬ Invertible (after convAC projAB) := by
  intro ⟨j, hj⟩
  have ha : j X3.c = X3.a := hj X3.a
  have hb : j X3.c = X3.b := hj X3.b
  rw [ha] at hb
  exact X3.noConfusion hb

/-- 反例二：混合算子不幂等——a 经一遭到 c，再遭到 a，回不到 c。 -/
theorem mixed_not_idempotent : ¬ Idempotent (after convAC projAB) := by
  intro h
  have h1 : X3.a = X3.c := h X3.a
  exact X3.noConfusion h1

/-! ## 公理依赖清单（证书用：应零公理依赖） -/

#print axioms rep_closure
#print axioms mixed_not_invertible
#print axioms mixed_not_idempotent
