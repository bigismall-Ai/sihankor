/-
================================================================================
AX-APPEND.lean — 追加账本无删除算子：Lean 4 机器检查证明（公理升格试金石）
================================================================================

对应公理：core/mathematical-model/_axioms/AX-APPEND.toml
    axiom_id = "AX-APPEND"
    statement = "¬∃ d . d(append(L, e)) = L"        （provenance: tide-poc）

结论先行（大白话，逻辑符号对照：∀ 对所有／∃ 存在／¬ 不成立／++ 拼接／
[e] 只装 e 一个元素的表）：

  0. 公理原句若按字面读成「不存在任何全函数 d : List α → List α 使得
     d (L ++ [e]) = L 对一切 L、e 成立」——这句话是【假】的。第 0 节给出
     机器检查的反例：自写函数 del（去掉最后一项；等价于核心库的
     List.dropLast）对一切 L、e 都满足 del (L ++ [e]) = L。也就是说，在
     「任意函数」的口径下追加是有全左逆的，公理按字面直译升不了定理。

  1. 公理真正想说、也是本文件实际证成的，是它的「代数上不可表达」口径：
     d 只能取账本语言里拼得出的算子。分三层，由弱到强——

       定理 A（追加保长不等）：对一切 L、e 有 length L < length (L ++ [e])。
              账越追越长，长度只增不减。
       定理 B（自由幺半群无逆元）：只要有事件 a 在，就不存在函数 inv 使
              L ++ inv L = [] 对一切 L 成立——追加账本永远成不了群，
              「整体撤回」无门。（左逆版本 inv L ++ L = [] 同理对称成立。）
       定理 C（删除不可定义·主定理）：把「账本语言拼得出的算子」形式化
              为词项 t：变量 x｜空表 []｜事件常量 ev a｜二元拼接 app。
              则不存在 t 使 evalTerm (L ++ [e]) t = L 对一切 L、e 成立。
              这是 AX-APPEND 原句「¬∃ d」的真身：∃ 的辖域从「任意函数」
              收窄为「追加语言的词项」，收窄后的否定才成立。

  2. 陈述的实际强度与边缘情形（升格公理时必须照抄的口径）：
       - 定理 B、C 以「取到一个具体事件 a : α」为前提（即事件字母表非空）。
         α 为空时 List α 只有空表一张，任何算子平凡，「删除」居然成立——
         但那不是账本：AX-APPEND 管的是有真实事件会追加进来的日志。
       - 定理 C 的 d 限于追加语言词项（ATerm），不是任意函数；任意函数
         版本已被第 0 节证伪。原句 d(append(L, e)) = L 升格时须按此口径
         改写，否则升不上去。
       - 定理 C 的 ∀ 不限 L 非空、不限 e，无任何「空表例外」——原句担心的
         边缘问题不出现在真命题里；出问题的是「任意函数」口径本身。
       - 证明骨架全部是长度论证：追加使长度严格 +1；词项输出长度
         ＝ 变量出现次数 × 输入长度 ＋ 常量长度。含变量 ≥ 1 次的词项，
         喂进更长的输入，输出比输入还长，等式长度对不上；不含变量的词项
         输出是常数，换一张更长的账就对不上。

依赖与校验：仅 Lean 4 核心库（Init），零 import、不用 mathlib、不用 lake。
    校验命令（单命令直跑，不落盘产物）：  lean AX-APPEND.lean
    通过标准：退出码 0、无 error（末尾 #print axioms 的 info 输出属正常）。
    （Lean 4 没有 #lang 机制；本文件不带 import，默认挂 Init 预载。）
================================================================================
-/

/-! ## 第 0 节：公理原句按字面直译是假命题（机器检查的反例）

`del`＝「去掉最后一项」（核心库 List.dropLast 的手工复刻，不依赖其版本）。
它对一切 L、e 同时满足 del (L ++ [e]) = L——所以「不存在任意全函数 d」被
直接证伪。这层反例本身也是试金石的一部分：它把公理的正确读法逼了出来。 -/

/-- 去掉最后一项：空表与单元素表都回到空表，其余保留前面所有项。 -/
def del {α : Type u} : List α → List α
  | [] => []
  | [_] => []
  | a :: b :: r => a :: del (b :: r)

theorem del_snoc {α : Type u} (e : α) : ∀ (L : List α), del (L ++ [e]) = L
  | [] => rfl
  | [_] => rfl
  | a :: b :: r => by
      have ih := del_snoc e (b :: r)
      show a :: del ((b :: r) ++ [e]) = a :: b :: r
      rw [ih]

/-- AX-APPEND 原句在「d 为任意全函数」口径下的证伪：这样的 d 存在。 -/
theorem ax_append_literal_is_false {α : Type u} :
    ∃ d : List α → List α, ∀ (L : List α) (e : α), d (L ++ [e]) = L :=
  ⟨del, fun L e => del_snoc e L⟩

/-! ## 定理 A：追加保长不等（length L < length (L ++ [e])） -/

theorem snoc_length_succ {α : Type u} : ∀ (L : List α) (e : α),
    Nat.succ L.length = (L ++ [e]).length
  | [], _ => rfl
  | a :: rest, e => by
      have ih := snoc_length_succ rest e
      show Nat.succ (Nat.succ rest.length) = Nat.succ ((rest ++ [e]).length)
      rw [ih]

/-- 追加必使账变长：对一切 L、e，length L < length (L ++ [e])。 -/
theorem append_length_strict {α : Type u} (L : List α) (e : α) :
    L.length < (L ++ [e]).length := by
  have h := snoc_length_succ L e
  omega

/-! ## 定理 B：自由幺半群无逆元（非平凡字母表下不成群）

有事件 a 在，就不存在「整体逆」inv 使 L ++ inv L = [] 对一切 L 成立：
单元素账 [a] 无论追上什么，长度都 ≥ 1，永远回不到空账。长度论证，五行。 -/

theorem free_monoid_no_inverse {α : Type u} (a : α) :
    ¬ ∃ (inv : List α → List α), ∀ L : List α, L ++ inv L = [] := by
  intro ⟨inv, hinv⟩
  have h := hinv [a]                                -- h : [a] ++ inv [a] = []
  have h0 : ([a] ++ inv [a]).length = 0 := by simp [h]
  have hge : (1 : Nat) ≤ ([a] ++ inv [a]).length := by
    show (1 : Nat) ≤ Nat.succ ((inv [a]).length)    -- [a] ++ M ≡ a :: M
    omega
  omega                                             -- 长度既为 0 又 ≥ 1，矛盾

/-! ## 定理 C（主定理）：删除算子在追加语言中不可定义

「账本语言能拼出的算子」＝词项 t：变量 x ｜空表 []｜事件常量 ev a｜二元
拼接 app t1 t2——恰是自由幺半群的语言，里面没有（也写不出）任何逆元操作。
evalTerm M t 把 t 在「x := M」处求值。要证：没有任何 t 能充当删除算子。 -/

/-- 追加语言的词项（一元算子的语法树）。 -/
inductive ATerm (α : Type u) where
  | var : ATerm α                                   -- 变量 x
  | nil : ATerm α                                   -- 空表 []
  | ev  : α → ATerm α                               -- 事件常量
  | app : ATerm α → ATerm α → ATerm α               -- 二元拼接 ++

/-- 词项里变量出现的次数。 -/
def occ {α : Type u} : ATerm α → Nat
  | .var => 1
  | .nil => 0
  | .ev _ => 0
  | .app t1 t2 => occ t1 + occ t2

/-- 词项的常量长度（事件常量个数）。 -/
def clen {α : Type u} : ATerm α → Nat
  | .var => 0
  | .nil => 0
  | .ev _ => 1
  | .app t1 t2 => clen t1 + clen t2

/-- 求值：把词项里的变量 x 代成 M。 -/
def evalTerm {α : Type u} (M : List α) : ATerm α → List α
  | .var => M
  | .nil => []
  | .ev a => [a]
  | .app t1 t2 => evalTerm M t1 ++ evalTerm M t2

/-- 辅助：拼接的长度可加（自证，不依赖核心库引理名）。 -/
theorem list_length_append {α : Type u} (L M : List α) :
    (L ++ M).length = L.length + M.length := by
  induction L with
  | nil =>
      show M.length = (0 : Nat) + M.length
      rw [Nat.zero_add]
  | cons a rest ih =>
      show Nat.succ ((rest ++ M).length) = Nat.succ rest.length + M.length
      rw [Nat.succ_add, ih]

/-- 计量引理：任何词项的输出长度 ＝ 变量次数 × 输入长度 ＋ 常量长度。 -/
theorem evalTerm_length {α : Type u} (M : List α) (t : ATerm α) :
    (evalTerm M t).length = occ t * M.length + clen t := by
  induction t with
  | var =>
      show M.length = 1 * M.length + 0
      rw [Nat.one_mul, Nat.add_zero]
  | nil =>
      show (0 : Nat) = 0 * M.length + 0
      rw [Nat.zero_mul, Nat.add_zero]
  | ev _ =>
      show (1 : Nat) = 0 * M.length + 1
      rw [Nat.zero_mul, Nat.zero_add]
  | app t1 t2 ih1 ih2 =>
      show (evalTerm M t1 ++ evalTerm M t2).length
        = (occ t1 + occ t2) * M.length + (clen t1 + clen t2)
      rw [list_length_append, ih1, ih2, Nat.add_mul]
      omega

/-- 不含变量的词项与输入无关（输出是常数表）。 -/
theorem evalTerm_occ_zero {α : Type u} :
    ∀ (t : ATerm α), occ t = 0 → ∀ (M N : List α), evalTerm M t = evalTerm N t := by
  intro t
  induction t with
  | var =>
      intro h _ _
      have h1 : (1 : Nat) = 0 := h                  -- occ .var ≡ 1
      exact absurd h1 (Nat.succ_ne_zero Nat.zero)
  | nil => intro _ _ _; rfl
  | ev _ => intro _ _ _; rfl
  | app t1 t2 ih1 ih2 =>
      intro h M N
      have hs : occ t1 + occ t2 = 0 := h            -- occ (.app t1 t2) ≡ occ t1 + occ t2
      have e1 : occ t1 = 0 := by omega
      have e2 : occ t2 = 0 := by omega
      show evalTerm M t1 ++ evalTerm M t2 = evalTerm N t1 ++ evalTerm N t2
      rw [ih1 e1 M N, ih2 e2 M N]

/-- 主定理：追加语言的任何词项都当不成删除算子。

    ¬ ∃ t, ∀ L e, evalTerm (L ++ [e]) t = L

    分两路都推出矛盾：
      词项不含变量 → 输出是常数，取 L 比常数长即对不上（定理 A）；
      词项含变量   → 输出长度 ≥ 1×(输入长度) ≥ 1，喂空账也得不出空账。 -/
theorem no_term_deletion {α : Type u} (a : α) :
    ¬ ∃ (t : ATerm α), ∀ (L : List α) (e : α), evalTerm (L ++ [e]) t = L := by
  intro ⟨t, ht⟩
  by_cases hocc : occ t = 0
  · -- 词项不含变量：输出是常数；换一张更长的账就露馅
    have hconst : ∀ M : List α, evalTerm M t = evalTerm [] t :=
      fun M => evalTerm_occ_zero t hocc M []
    have h1 := ht (evalTerm [] t ++ [a]) a
    rw [hconst] at h1
    -- h1 : evalTerm [] t = evalTerm [] t ++ [a]（常数 ＝ 常数再追加一项）
    have h2 : (evalTerm [] t).length = (evalTerm [] t ++ [a]).length :=
      congrArg List.length h1
    have h3 : (evalTerm [] t).length < (evalTerm [] t ++ [a]).length :=
      append_length_strict (evalTerm [] t) a
    omega
  · -- 词项含变量 ≥ 1 次：输出长度 ≥ 输入长度＋1，等式长度对不上
    have hpos : (1 : Nat) ≤ occ t := by omega
    have h1 : evalTerm [a] t = [] := ht [] a
    have h0 : (evalTerm [a] t).length = 0 := congrArg List.length h1
    have hlen : (evalTerm [a] t).length = occ t + clen t := by
      have h := evalTerm_length [a] t
      have hone : ([a] : List α).length = 1 := rfl
      rw [hone, Nat.mul_one] at h
      exact h
    have hge : (1 : Nat) ≤ occ t + clen t := by omega
    omega

/-! ## 公理依赖清单（证书用：应只见类型论内置公理，无选择公理则更干净） -/

#print axioms ax_append_literal_is_false
#print axioms append_length_strict
#print axioms free_monoid_no_inverse
#print axioms no_term_deletion
