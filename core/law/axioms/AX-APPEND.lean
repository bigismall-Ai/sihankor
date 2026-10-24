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

/-! ## 第 D 节：fold 对拼接是幺半群同态（fold_identities 的规格性质）

tide_poc 的 fold_identities 用 List.foldl applyEv 从账本重放身份表
（py/tide_poc.py 五之二节）。同态性说的是：重放一张拼接起来的账＝
先重放前半、再从其结果重放后半。两层定理：
  - 抽象层（foldl_monoid_hom）：对结合运算 op 与（左、右）单位元 e，
    foldl 把自由幺半群（List，++，[]）同态地映到（X，op，e）：
    foldl e (l1 ++ l2) = op (foldl e l1) (foldl e l2)。
  - 具体层（replay_concat）：注册／更新／退役三类事件的身份表重放
    对账本拼接满足同态（fold_identities 的「分段重放＝整账重放」）。 -/

/-- 一般 foldl 的拼接分解（无任何代数假设；foldl_append 的自证复刻）。 -/
theorem foldl_append_gen {X : Type u} {Y : Type v} (op : X → Y → X) :
    ∀ (a : X) (l1 l2 : List Y), List.foldl op a (l1 ++ l2) = List.foldl op (List.foldl op a l1) l2 := by
  intro a l1
  induction l1 generalizing a with
  | nil => intro l2; rfl
  | cons x t ih => intro l2; simp only [List.cons_append, List.foldl_cons]; exact ih (op a x) l2

/-- 单位换基：任意初值 x 的 foldl ＝ x op 上「从 e 起的 foldl」（结合律＋双边单位）。 -/
theorem foldl_op_unit {X : Type u} (op : X → X → X) (e : X)
    (hassoc : ∀ x y z : X, op (op x y) z = op x (op y z))
    (hlid : ∀ x : X, op e x = x) (hrid : ∀ x : X, op x e = x) :
    ∀ (l : List X) (x : X), List.foldl op x l = op x (List.foldl op e l) := by
  intro l
  induction l with
  | nil => intro x; exact (hrid x).symm
  | cons a t ih =>
      intro x
      show List.foldl op (op x a) t = op x (List.foldl op (op e a) t)
      rw [ih (op x a), ih (op e a), hlid a, hassoc x a (List.foldl op e t)]

/-- 幺半群同态：foldl 把（List，++，[]）映到（X，op，e），拼接映射为 op。 -/
theorem foldl_monoid_hom {X : Type u} (op : X → X → X) (e : X)
    (hassoc : ∀ x y z : X, op (op x y) z = op x (op y z))
    (hlid : ∀ x : X, op e x = x) (hrid : ∀ x : X, op x e = x)
    (l1 l2 : List X) :
    List.foldl op e (l1 ++ l2) = op (List.foldl op e l1) (List.foldl op e l2) := by
  rw [foldl_append_gen op e l1 l2, foldl_op_unit op e hassoc hlid hrid l2]

/-- 名字与文本统一用字符表（与 Python 字符串同构）。 -/
abbrev Name := List Char

/-- 账本事件（重放三类：注册／更新／退役——照 fold_identities）。 -/
inductive Ev where
  | reg : Name → Name → Ev
  | upd : Name → Name → Ev
  | ret : Name → Ev

/-- 身份表（关联表模型；首见即最新，对应 dict 后写覆盖前写）。 -/
abbrev Env := List (Name × Name)

def putEnv (k v : Name) (env : Env) : Env := (k, v) :: env

def delEnv (k : Name) (env : Env) : Env := env.filter (fun p => p.1 != k)

def applyEv (env : Env) : Ev → Env
  | .reg k v => putEnv k v env
  | .upd k v => putEnv k v env
  | .ret k => delEnv k env

/-- 账本重放（照 fold_identities：List.foldl applyEv）。 -/
def replay (env : Env) (l : List Ev) : Env := List.foldl applyEv env l

/-- 具体层同态：重放拼接账＝先重放前半、再从其结果重放后半。 -/
theorem replay_concat (env : Env) (l1 l2 : List Ev) :
    replay env (l1 ++ l2) = replay (replay env l1) l2 :=
  foldl_append_gen applyEv env l1 l2

/-! ## 第 E 节：哈希链自洽（append_event／verify_chain 的规格性质）

tide_poc 的 append_event 记 prev＝前事件哈希、hash＝H(prev|type|payload)，
verify_from 逐事件核对 prev 链与哈希。三层定理（哈希取抽象单射
appendHash——AX-HASH 同款密码学假设，显式声明不证）：
  - chain_verified：链良构 ⟹ 验证函数全程通过（对任意前缀亦然，见
    verified_prefix）。
  - tamper_breaks：链上任一事件只改 payload（prev/tag 不动）必使链不再
    良构——哈希单射下「账本不能静默改史」。 -/

opaque appendHash : Name → Name

axiom appendHash_inj : ∀ (a b : Name), appendHash a = appendHash b → a = b

/-- 带链字段的账本事件。 -/
structure ChEv where
  ty : Name
  payload : Name
  prev : Name
  tag : Name

def mkChEv (prev ty payload : Name) : ChEv :=
  { ty, payload, prev, tag := appendHash (prev ++ ['|'] ++ ty ++ ['|'] ++ payload) }

/-- 单事件自洽：tag ＝ H(prev | type | payload)（照 append_event 的拼法）。 -/
def okEv (ev : ChEv) : Prop :=
  ev.tag = appendHash (ev.prev ++ ['|'] ++ ev.ty ++ ['|'] ++ ev.payload)

/-- 链良构：prev 逐环咬合 genesis、每环 tag 自洽（归纳定义）。 -/
inductive ChainFrom : Name → List ChEv → Prop
  | nil (g : Name) : ChainFrom g []
  | cons (g : Name) (ev : ChEv) (rest : List ChEv) :
      ev.prev = g → okEv ev → ChainFrom ev.tag rest → ChainFrom g (ev :: rest)

/-- 验证谓词（照 verify_chain 的逐事件核对，Prop 形）。 -/
def Verified (g : Name) : List ChEv → Prop
  | [] => True
  | ev :: t => ev.prev = g ∧ okEv ev ∧ Verified ev.tag t

/-- 良构链全程通过验证。 -/
theorem chain_verified : ∀ (g : Name) (L : List ChEv), ChainFrom g L → Verified g L
  | _, [], _ => trivial
  | _, _, ChainFrom.cons _ _ _ hprev hok hrest => ⟨hprev, hok, chain_verified _ _ hrest⟩

/-- 良构链的任意前缀仍良构（验证对前缀成立）。 -/
theorem chain_prefix (g : Name) : ∀ (L : List ChEv), ChainFrom g L →
    ∀ (pre sfx : List ChEv), L = pre ++ sfx → ChainFrom g pre := by
  intro L
  induction L generalizing g with
  | nil =>
      intro _ pre sfx hL
      cases pre with
      | nil => exact ChainFrom.nil g
      | cons e t => simp only [List.cons_append] at hL; exact absurd hL (by simp)
  | cons ev rest ih =>
      intro h pre sfx hL
      cases pre with
      | nil => exact ChainFrom.nil g
      | cons e t =>
          simp only [List.cons_append] at hL
          injection hL with he hrest
          subst he
          cases h with
          | cons _ _ _ hprev hok hch =>
              exact ChainFrom.cons g ev t hprev hok (ih ev.tag hch t sfx hrest)

/-- 良构链的前缀通过验证。 -/
theorem verified_prefix (g : Name) (L : List ChEv) (h : ChainFrom g L)
    (pre sfx : List ChEv) (hL : L = pre ++ sfx) : Verified g pre :=
  chain_verified g pre (chain_prefix g L h pre sfx hL)

theorem append_right_cancel : ∀ (p a b : Name), p ++ a = p ++ b → a = b
  | [], _, _, h => h
  | c :: t, a, b, h => by
      simp only [List.cons_append] at h
      injection h with _ h'
      exact append_right_cancel t a b h'

/-- 链上任意位置的事件都自洽（从良构链抽取第 k 环的 okEv）。 -/
theorem chain_nth_ok : ∀ (pre : List ChEv) (g : Name) (e : ChEv) (sfx : List ChEv),
    ChainFrom g (pre ++ e :: sfx) → okEv e
  | [], _, _, _, h => by
      cases h with | cons _ _ _ _ hok _ => exact hok
  | p :: t, g, e, sfx, h => by
      cases h with
      | cons _ _ _ _ _ hrest => exact chain_nth_ok t _ e sfx hrest

/-- 篡改必破链：只改任一事件的 payload（prev/tag 不动）必不再良构。
    哈希单射下，同 tag 两拼相等逼 payload 相等——与篡改前提矛盾。 -/
theorem tamper_breaks (g : Name) (L : List ChEv) (h : ChainFrom g L)
    (pre : List ChEv) (ev : ChEv) (sfx : List ChEv) (hL : L = pre ++ ev :: sfx)
    (p' : Name) (hne : p' ≠ ev.payload) :
    ¬ ChainFrom g (pre ++ { ev with payload := p' } :: sfx) := by
  intro htam
  have h1 : okEv { ev with payload := p' } := chain_nth_ok pre g _ sfx htam
  have h2 : okEv ev := chain_nth_ok pre g ev sfx (hL ▸ h)
  simp only [okEv] at h1 h2
  have h3 : ev.prev ++ ['|'] ++ ev.ty ++ ['|'] ++ p'
      = ev.prev ++ ['|'] ++ ev.ty ++ ['|'] ++ ev.payload :=
    appendHash_inj _ _ (h1.symm.trans h2)
  exact hne (append_right_cancel _ _ _ h3)

/-! ## 公理依赖清单（证书用：应只见类型论内置公理，无选择公理则更干净；
    第 E 节各定理另含显式声明的 appendHash_inj——密码学假设） -/

#print axioms ax_append_literal_is_false
#print axioms append_length_strict
#print axioms free_monoid_no_inverse
#print axioms no_term_deletion
#print axioms foldl_monoid_hom
#print axioms replay_concat
#print axioms chain_verified
#print axioms verified_prefix
#print axioms tamper_breaks
