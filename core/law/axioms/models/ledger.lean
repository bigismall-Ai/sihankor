/-
  models/ledger.lean —— 活页账簿（ledger）定义层（C-ledger 批，2026-12-04）。

  这是 ledger 书公式级证明共用的唯一符号落地处：证明文件本身只写 theorem，
  不重复定义（检查命令由 py/formula_link.py 把本文件前置到证明文件再交给 lean）。
  每个 def 头部注出处：模型书条文号 ＋ 符号表类型 ＋（有实现时）py/ 落点。

  模型边界（必须先读）：
    · core/law/sorts.toml 把 id 记作不透明种类；本模型把「一页」实现为记录 Page
      （语义身份、决定哈希、检查点头／检查点页／控制页三个标志）。公式里的
      `set id` 按签名档渲染成 `List SId`，与 py/page_ledger 的页序列同构。
    · `nodup`／`union` 取 py/page_ledger/dag.py:241 `union` 的「按页号查重并集」
      最小读法：同号去重、不增不删。同号异字节即抛是执法面错误路径，不在本模型
      正命题取值面内（照 TID-06／B1 PGL-04 先例如实声明）。
    · `ancestor`／`adjudged` 在本定义层是**不透明关系**（opaque）：页图与裁决页
      是运行时账体数据，本批没有把它们建成有限模型。本批链接定理（PGL-09／14）
      只用到「同一个祖先符号在公式两边出现」，不证图语义；PGL-03 的图语义因
      公式缺 `acyclic(Pg)` 前提未证（反例见 core/law/axioms/PGL-03.counterexample.lean）。
    · `checkpoint_red` 取 py/page_ledger/checkpoint.py 两条现算的并集：
      `verify_monotonic`（检查点头分叉）与 `uncovered`（非控制页未被任何检查点
      头祖先覆盖）。这是公式原式逐字对应的读法，不另加判据。
  零 import（核心档，承 RUL lean-semantic-tier §二①）。
-/

-- ── 页记录与种类（core/law/sorts.toml：id） ─────────────────────────────────
structure Page where
  sidV      : List Char   -- 语义身份（签名档 sid : id -> id；PGL-09）
  dhV       : List Char   -- 决定哈希（签名档 dh : id -> id；PGL-09）
  ckheadV   : Bool        -- 检查点头标志（签名档 ckhead : id，PGL-14）
  ckptV     : Bool        -- 检查点页标志（签名档 ckpt : id，PGL-14）
  controlV  : Bool        -- 控制页标志（签名档 control_page : id，PGL-14）
  deriving DecidableEq, Repr
    -- sorts.toml id：一个对象的名字。本模型取「一页＝一条记录」（见头注模型边界）。

abbrev SId : Type := Page
    -- signature.toml 的 id 种类在本模型里的落地；公式的 set id → List SId。

opaque Pg : List SId
    -- 出处：signature.toml Pg : set id（账的页集合；PGL-01／03／14）。
    -- 模型边界：本批不建具体账体，Pg 取不透明常量（PGL-14 的公式没有把 Pg 量化成参数，
    -- 只对它陈述）；具体页集是运行时数据。

/-- 把一段字符表打成一个只带语义身份字段的页（供 sid／dh 返回值用）。 -/
def tag (s : List Char) : SId :=
  { sidV := s, dhV := [], ckheadV := false, ckptV := false, controlV := false }
    -- 模型读法：id 上的身份/哈希值仍用 id 种类表示（签名档 id -> id），
    -- 故把字符表包回一页；相等性由记录相等给出。

def sid (p : SId) : SId := tag p.sidV
    -- 出处：signature.toml sid : id -> id；py/page_ledger/page.py 的语义身份字段；PGL-09。
def dh (p : SId) : SId := tag p.dhV
    -- 出处：signature.toml dh : id -> id；py/page_ledger/page.py 的决定哈希字段；PGL-09。

-- ── 页图与裁决（不透明关系，见头注模型边界） ────────────────────────────────
opaque ancestor : SId → SId → Prop
    -- 出处：signature.toml ancestor : id -> id；py/page_ledger/dag.py:92 ancestors
    -- （沿 parents 边可达、不含自身）。本批不建页图，取不透明关系；PGL-03 未证。
opaque adjudged : SId → SId → Prop
    -- 出处：signature.toml adjudged : id -> id；py/page_ledger/conflict.py:278
    -- _resolves_entry（裁决页覆盖冲突双方且为双方后代）。本批不建裁决页面。

-- ── 检查点面 ────────────────────────────────────────────────────────────────
def ckhead (c : SId) : Prop := c.ckheadV = true
    -- 出处：signature.toml ckhead : id；py/page_ledger/checkpoint.py:79
    -- checkpoint_heads（未被别的检查点作祖先的检查点头）；PGL-14。
def ckpt (c : SId) : Prop := c.ckptV = true
    -- 出处：signature.toml ckpt : id；py/page_ledger/checkpoint.py 的 kind=checkpoint；PGL-14。
def control_page (p : SId) : Prop := p.controlV = true
    -- 出处：signature.toml control_page : id；py/page_ledger/checkpoint.py 的控制页豁免面；PGL-14。

/-- 检查点面出红：检查点头分叉 ∨ 存在非控制页未被任一检查点头祖先覆盖。
    逐字对应 ledger.toml PGL-14。 -/
def checkpoint_red (Pg : List SId) : Prop :=
  (∃ c1 : SId, ∃ c2 : SId, (ckhead c1 ∧ ckhead c2) ∧ c1 ≠ c2) ∨
  (∃ p : SId, (p ∈ Pg ∧ ¬ control_page p) ∧
    ¬ (∃ c : SId, (ckpt c ∧ ckhead c) ∧ ancestor p c))
    -- 出处：signature.toml checkpoint_red : set id；PGL-14；
    -- py/page_ledger/checkpoint.py:102 verify_monotonic ＋ :110 uncovered。

-- ── 冲突判定（决定唯一） ────────────────────────────────────────────────────
/-- 冲突对未裁决：同语义身份 ∧ 决定不同 ∧ 互不为祖先 ∧ 无裁决覆盖。
    逐字对应 ledger.toml PGL-09（括号按公式 AST 的左结合次序写，定理为 Iff.rfl）。 -/
def unresolved (a b : SId) : Prop :=
  ((((sid a = sid b ∧ dh a ≠ dh b) ∧ ¬ ancestor a b) ∧ ¬ ancestor b a)
    ∧ ¬ adjudged a b)
    -- 出处：signature.toml unresolved : id -> id；PGL-09；
    -- py/page_ledger/conflict.py:293 unresolved（冲突表为空＝全部已裁）。

-- ── 按页号并集（并集幂等） ──────────────────────────────────────────────────
/-- 规范形（无重复元素）的页序列谓词：头不在尾里，尾也规范。 -/
def nodup : List SId → Prop
  | [] => True
  | x :: xs => x ∉ xs ∧ nodup xs
    -- 出处：signature.toml nodup : set id；PGL-04。

/-- 页号在册的布尔判定（DecidableEq 判等，非自由 BEq）。 -/
def memB (x : SId) : List SId → Bool
  | [] => false
  | y :: ys => if x = y then true else memB x ys

/-- 按页号查重并集：第一册逐个页号查重后并入第二册（已在并果里就丢）。 -/
def union : List SId → List SId → List SId
  | [], ys => ys
  | x :: xs, ys =>
      let r := union xs ys
      if memB x r then r else x :: r
    -- 出处：signature.toml union : set id -> set id -> set id；PGL-04；
    -- py/page_ledger/dag.py:241 union（同号同字节去重；异字节同号抛错不入式）。

/-- 辅理一（memB 合声）：页号在册则查真——成员判定不漏。 -/
theorem memB_sound (s : List SId) (z : SId) (h : z ∈ s) : memB z s = true := by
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
theorem union_drop_all (xs ys : List SId)
    (h : ∀ z, z ∈ xs → memB z ys = true) : union xs ys = ys := by
  induction xs with
  | nil => rfl
  | cons x tl ih =>
      simp only [union]
      have htl : union tl ys = ys := ih (fun z hz => h z (List.mem_cons_of_mem _ hz))
      have hx : memB x (union tl ys) = true := by
          rw [htl]; exact h x List.mem_cons_self
      rw [hx, htl]; rfl

/-- 辅理三：自并恒等——账册自己并自己，一页不增一页不丢（保留 nodup 前提
    以与公式逐字对表；本辅理实际对任意账册成立，比公式更强）。 -/
theorem union_self (s : List SId) (_h : nodup s) : union s s = s := by
  refine union_drop_all s s (fun z hz => ?_)
  exact memB_sound s z hz
