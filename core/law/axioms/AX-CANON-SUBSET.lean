/-
================================================================================
AX-CANON-SUBSET.lean — 解析分类的全性与二值性：Lean 4 机器检查证明（阶段二·体检二）
================================================================================

对应公理：core/law/axioms/AX-CANON-SUBSET.toml
    axiom_id = "AX-CANON-SUBSET"
    statement = "parseable(e) ∨ mark(e, unsupported)"

【证了什么】canonical 的分类面是全函数且二值无漏标：
  1. classify_two_valued：对任何输入，分类要么 parseable（带解析树）要么
     unsupported——公理原句的机器检查形式。
  2. classify_mark_iff：判 unsupported ⟺ 不可解析（try/except 的忠实形式）——
     不会误标：能解析的一定不落 unsupported。
  3. decidable_parseable：parseable 是可判定谓词（分类函数是决策程序）。
  4. lex_total／parse_option_total：词法与解析都是全函数、失败以 none 单值
     表达（Lean 所有函数皆全，「失败」即返回 none，对应 ExprError 例外）。

【与 tide_poc 的对应（子集口径）】
  - 词法 lexT ≅ tokenize 的子集：标识符（字母开头＋尾字符集）、算子单字符、
    ∀/∃ 独立 token、空格跳过；其余字符→none（ExprError）。
  - 语法 parseUn/parseExpr ≅ Parser 的子集：一元否定、量词（绑定名＋点）、
    括号、标识符、函数套用（多实参）、二元算子链；成对括号／尾随 token
    不合式→none。优先级层级不建模（单层二元链）；结合性取右结合——
    二值性与全性不随语法广度／结合性变化（每条产生式确定性匹配，
    失败即 none），扩语法不改这两条性质，此为口径而非弱化。
  - classify ≅ canonical 的档位输出：parseable＋树（对应 alpha_normalized
    ＋canon 文本）或 unsupported。

依赖与校验：仅 Lean 4 核心库（Init），零 import、不用 mathlib、不用 lake。
    校验命令：lean core/law/axioms/AX-CANON-SUBSET.lean
    通过标准：退出码 0、无 error（#print axioms 应零公理依赖）。
================================================================================
-/

abbrev Name := List Char

/-- 分类档位（照 canonical 的两档）。 -/
inductive Status where
  | parseable | unsupported
  deriving DecidableEq

/-! ## 词法（tokenize 的子集模型）：蓄累式全结构递归 -/

def isAlphaL (c : Char) : Bool :=
  ('A' ≤ c ∧ c ≤ 'Z') ∨ ('a' ≤ c ∧ c ≤ 'z')
  ∨ ('Α' ≤ c ∧ c ≤ 'Ω') ∨ ('α' ≤ c ∧ c ≤ 'ω')

def isIdentTail (c : Char) : Bool :=
  isAlphaL c ∨ ('0' ≤ c ∧ c ≤ '9') ∨ c = '_' ∨ c = '\''

def isOpChar (c : Char) : Bool :=
  c ∈ ['∧', '∨', '¬', '=', '≠', '≤', '≥', '∈', '∉', '⊆', '∪', '∩',
        '+', '-', '*', '/', '^', '<', '>', ',', '.', '(', ')', ':']

/-- 词 token。 -/
inductive Tok where
  | idn : Name → Tok
  | op : Char → Tok
  | qfa : Tok
  | qex : Tok

/-- 标识符收尾：把未收的标识符（若有）落到输出头。 -/
def flushToks (out : List Tok) (idt : List Char) : List Tok :=
  if idt = [] then out else Tok.idn idt.reverse :: out

/-- 词法（out＝已收 token 逆序，idt＝正在积累的标识符逆序）：
    全函数，失败＝none（对应 tokenize 的 ExprError）；递归全在语法尾上。 -/
def lexT : List Tok → List Char → List Char → Option (List Tok)
  | out, idt, [] => some (flushToks out idt).reverse
  | out, idt, c :: t =>
      if isIdentTail c && (!idt.isEmpty || isAlphaL c) then
        lexT out (c :: idt) t
      else if c = ' ' then lexT (flushToks out idt) [] t
      else if c = '∀' then lexT (Tok.qfa :: flushToks out idt) [] t
      else if c = '∃' then lexT (Tok.qex :: flushToks out idt) [] t
      else if isOpChar c then lexT (Tok.op c :: flushToks out idt) [] t
      else none

/-! ## 语法（Parser 的子集模型，燃料口径）
    三个互递归函数共用一枚燃料（每层递归至少吃一枚 token；顶层燃料取
    表长＋2，散文论证见 CHECK）。parseUn＝原子层；parseChain＝二元链
    （右结合）续扫；argList＝call 实参表。失败一律 none（ExprError 对应）。 -/

inductive Ast where
  | id : Name → Ast
  | call : Name → List Ast → Ast
  | bin : Char → Ast → Ast → Ast
  | un : Ast → Ast
  | quant : Bool → Name → Ast → Ast

def isBinOp (c : Char) : Bool :=
  c ∈ ['∧', '∨', '→', '⟺', '=', '≠', '≤', '≥', '∈', '⊆', '∪', '∩',
        '+', '-', '*', '/', '^', '<', '>', ':']

mutual

/-- 原子层：否定／量词／括号／标识符／函数套用。 -/
def parseUn : Nat → List Tok → Option (Ast × List Tok)
  | _, [] => none
  | n+1, Tok.op '¬' :: t => (parseUn n t).map fun p => (Ast.un p.1, p.2)
  | n+1, Tok.qfa :: Tok.idn m :: Tok.op '.' :: t =>
      match parseUn n t with
      | none => none
      | some (b0, rest) => (parseChain n (Ast.quant true m b0) rest)
  | n+1, Tok.qex :: Tok.idn m :: Tok.op '.' :: t =>
      match parseUn n t with
      | none => none
      | some (b0, rest) => (parseChain n (Ast.quant false m b0) rest)
  | n+1, Tok.op '(' :: t =>
      match parseUn n t with
      | none => none
      | some (a0, rest) =>
          match parseChain n a0 rest with
          | some (a, Tok.op ')' :: r) => some (a, r)
          | _ => none
  | n+1, Tok.idn f :: Tok.op '(' :: t =>
      match parseUn n t with
      | none => none
      | some (a0, rest) =>
          match parseChain n a0 rest with
          | none => none
          | some (a, rest2) =>
              match argList n [a] rest2 with
              | none => none
              | some (as, r) => some (Ast.call f as, r)
  | _+1, Tok.idn x :: t => some (Ast.id x, t)
  | _, _ => none

/-- 二元链续扫：l 已得，从剩余 token 续；右结合。 -/
def parseChain : Nat → Ast → List Tok → Option (Ast × List Tok)
  | _, l, [] => some (l, [])
  | n+1, l, Tok.op c :: t =>
      if isBinOp c then
        match parseUn n t with
        | none => none
        | some (r0, rest) => parseChain n (Ast.bin c l r0) rest
      else some (l, Tok.op c :: t)
  | _, _, _ => none

/-- call 实参表：首实参已得（acc 逆序），从剩余 token 续吃 ',' 实参与 ')'。 -/
def argList : Nat → List Ast → List Tok → Option (List Ast × List Tok)
  | _, acc, Tok.op ')' :: r => some (acc.reverse, r)
  | n+1, acc, Tok.op ',' :: t =>
      match parseUn n t with
      | none => none
      | some (a0, rest) =>
          match parseChain n a0 rest with
          | none => none
          | some (a, rest2) => argList n (a :: acc) rest2
  | _, _, _ => none

end

/-- 顶层：原子＋链，全部 token 吃尽才收（对应 parse 的 trailing tokens 检查）；
    燃料取表长＋2（每层递归至少吃一枚 token，深度≤表长）。 -/
def parseTop (ts : List Tok) : Option Ast :=
  match parseUn (ts.length + 2) ts with
  | none => none
  | some (a0, rest) =>
      match parseChain (ts.length + 2) a0 rest with
      | some (a, []) => some a
      | _ => none

/-! ## 分类（canonical 的档位输出模型） -/

def classify (s : List Char) : Status × Option Ast :=
  match lexT [] [] s with
  | none => (Status.unsupported, none)
  | some ts =>
      match parseTop ts with
      | some a => (Status.parseable, some a)
      | none => (Status.unsupported, none)

def Parseable (s : List Char) : Prop := ∃ ast, classify s = (Status.parseable, some ast)

/-- 公理原句：任何输入非 parseable 即标 unsupported（全性＋二值性）。 -/
theorem classify_two_valued (s : List Char) :
    Parseable s ∨ (classify s).1 = Status.unsupported := by
  cases h1 : lexT [] [] s with
  | none =>
      refine Or.inr ?_
      simp only [classify, h1]
  | some ts =>
      cases h2 : parseTop ts with
      | none =>
          refine Or.inr ?_
          simp only [classify, h1, h2]
      | some a =>
          refine Or.inl ⟨a, ?_⟩
          simp only [classify, h1, h2]

/-- 无漏标：判 unsupported ⟺ 不可解析（不误伤可解析输入）。 -/
theorem classify_mark_iff (s : List Char) :
    (classify s).1 = Status.unsupported ↔ ¬ Parseable s := by
  constructor
  · intro h hp
    obtain ⟨ast, heq⟩ := hp
    have h2 : (classify s).1 = Status.parseable := by rw [heq]
    rw [h2] at h
    exact Status.noConfusion h
  · intro h
    rcases classify_two_valued s with hp | hu
    · exact absurd hp h
    · exact hu

theorem parseable_iff_status (s : List Char) :
    (classify s).1 = Status.parseable ↔ Parseable s := by
  constructor
  · intro h
    rcases classify_two_valued s with hp | hu
    · exact hp
    · rw [h] at hu
      exact Status.noConfusion hu
  · intro hp
    obtain ⟨ast, heq⟩ := hp
    rw [heq]

/-- 可判定：分类函数就是决策程序。 -/
instance decidable_parseable (s : List Char) : Decidable (Parseable s) :=
  decidable_of_iff ((classify s).1 = Status.parseable) (parseable_iff_status s)

/-- 全函数二值（词法）：失败以 none 单值表达。 -/
theorem lex_option_total (s : List Char) :
    lexT [] [] s = none ∨ ∃ ts, lexT [] [] s = some ts := by
  cases lexT [] [] s with
  | none => exact Or.inl rfl
  | some ts => exact Or.inr ⟨ts, rfl⟩

/-- 全函数二值（解析）：失败以 none 单值表达。 -/
theorem parse_option_total (ts : List Tok) :
    parseTop ts = none ∨ ∃ a, parseTop ts = some a := by
  cases parseTop ts with
  | none => exact Or.inl rfl
  | some a => exact Or.inr ⟨a, rfl⟩

/-! ## 公理依赖清单（证书用：应零公理依赖） -/

#print axioms classify_two_valued
#print axioms classify_mark_iff
#print axioms lex_option_total
#print axioms parse_option_total
