/-
  models/nameplate.lean —— 铭牌登记（nameplate-registry）定义层。

  这是公式级证明共用的唯一符号落地处：证明文件本身只写 theorem，不重复定义
  （检查命令由 py/formula_link.py 把本文件前置到证明文件再交给 lean）。
  每个 def 头部注出处：模型书条文号 ＋ 符号表类型 ＋（有实现时）py/ 落点。

  模型边界（必须先读）：
    · core/law/sorts.toml 把 id 记作不透明种类（「只拿来认，不拿来算」）。本模型把
      「一条铭牌」实现为记录 Plate：记录字段即铭牌三格＋验收面＋挂载判据——这正是
      NPL-01「铭牌三格」与 NPL-02／04「身份按挂载判」的读法；证明的是「铭牌投影
      自己的字段」，不是从运行时抽取的实现。
    · canon 取其最小读法「去首尾空白」（规范形公理 AX-CANON-SUBSET 只要求 canon 是
      规范形，未钉具体算法）；因此本模型里 canon 的幂等/单射性质不外推到运行时。
    · 身份＝（In, Out, Acc）三格，取自装载时会拒载、跑批时会判红的数据位
      （RUL device-identity-by-mount §二／§三）；admit 是「进得了册」这一前提的模型读法
      （同 RUL §二第 3 条：进不了册的不参与判重）。
  零 import（核心档，承 RUL lean-semantic-tier §二①）。
-/

-- ── 种类（core/law/sorts.toml：id／content／claim／verdict） ────────────────
abbrev SContent : Type := List Char
    -- sorts.toml content：一段可存可取的内容（字节串），只保证能原样取回。
abbrev SClaim : Type := List Char
    -- sorts.toml claim：一条待验的说法；本模型取文本（gate 的产物）。
inductive SVerdict : Type where
  | deny
  | ask
  | allow
  deriving DecidableEq, Repr
    -- sorts.toml verdict：过／不过／认不出三档；NPL-17 的「判值闭集」即这三个构造子。

-- ── 铭牌记录与三格 ───────────────────────────────────────────────────────────
structure Plate where
  sigPair : SContent × SContent   -- 出处 ONT-01：sig(i) = (In(i), Out(i))（signature.toml：id -> prod content content）
  spec    : SContent              -- 出处 NPL-01「铭牌：口、规格、出处」的规格格
  prov    : SContent              -- 出处 NPL-01 的出处格
  verdict : SVerdict              -- 出处 NPL-17：铭牌自带的权限判值（三档之一）
  acc     : SContent              -- 出处 RUL device-identity-by-mount §二：验收面 Acc(d)＝设备自己那份验收
  cardOk  : Bool                  -- 出处 RUL device-identity-by-mount §二：admit(d) 的模型位（卡在册且对得上代码）
  deriving Repr

abbrev SId : Type := Plate
    -- sorts.toml id：一个对象的名字。本模型取「名字即铭牌」（见头注模型边界）。

def sig (i : SId) : SContent × SContent := i.sigPair
    -- 出处：signature.toml sig : id -> prod content content；ONT-01。
def spec (i : SId) : SContent := i.spec
    -- 出处：signature.toml spec : id -> content；NPL-01 第二格。
def prov (i : SId) : SContent := i.prov
    -- 出处：signature.toml prov : id -> content；NPL-01 第三格。
def plate_of (i : SId) : (SContent × SContent) × (SContent × SContent) :=
  (i.sigPair, (i.spec, i.prov))
    -- 出处 NPL-01：plate_of(i) = (sig(i), spec(i), prov(i))（元组右嵌套）。

-- ── 身份三格与进册（RUL device-identity-by-mount §二） ──────────────────────
def In (i : SId) : SContent := i.sigPair.1
    -- 出处：signature.toml In : id -> content；RUL device-identity-by-mount §二：
    -- In(d)＝卡上必填输入的契约名序（本模型取 sig 的第一格）。
def Out (i : SId) : SContent := i.sigPair.2
    -- 出处：signature.toml Out : id -> content；RUL 同上：Out(d)＝出侧（kind, contract）序。
def u_Acc (i : SId) : SContent := i.acc
    -- 出处：signature.toml Acc : id -> content；RUL device-identity-by-mount §二：
    -- Acc(d)＝验收面（文件名, 内容哈希）多重集。法条符号 `Acc`，定义层避 Lean 核心名。
def id_of (i : SId) : (SContent × SContent) × SContent := (i.sigPair, i.acc)
    -- 出处：signature.toml id_of : id -> prod (prod content content) content；NPL-02：
    -- id_of(d) = (In(d), Out(d), Acc(d))——身份三格，名字／说明／出处／实现路径都不进。
def u_admit (i : SId) : Prop := i.cardOk = true
    -- 出处：signature.toml admit : id；NPL-02：admit(d) ⟺ 有卡 ∧ 键集合规 ∧ 契约名全解得开
    -- ∧ 对得上代码 ∧ 验收内容算得出（本模型取 cardOk 这一位）。
    -- 法条符号 `admit` 与 Lean 保留字（tactic `admit`）撞名，lean-sketch 按 PRELUDE_CLASH
    -- 统一渲染成 `u_admit`（generated/lean 里即「axiom u_admit -- 原 admit」）；
    -- 定义层只留这一个名字，不用裸 `admit`（certificates 的 sorry／admit 禁令同此口径）。
def register (i : SId) : Prop := u_admit i
    -- 出处：signature.toml register : id；NPL-05：进得了册才许登记。

-- ── 规格规范形与解析 ────────────────────────────────────────────────────────
def nil : SContent := []
    -- 出处：signature.toml nil : content（空内容）。
def ltrim (cs : List Char) : List Char := cs.dropWhile Char.isWhitespace
def canon (s : SContent) : SContent := ltrim (ltrim s.reverse).reverse
    -- 出处：AX-CANON-SUBSET（规范形公理）＋ py/chat_entry.py:552 canon_text 的最小读法：
    -- 去首尾空白。核心库无 String.trim，故用 List.dropWhile 显式写（零 import，核心档）。
def parseable (s : SContent) : Prop := canon s ≠ nil
    -- 出处 NPL-11：parseable(x) ⟺ canon(x) ≠ nil（只用于文本规范化，不再进身份链）。

-- ── 闸与自动判定 ────────────────────────────────────────────────────────────
def none : SClaim := []
    -- 出处：signature.toml none : claim（空判读件）。
def auto (i : SId) : Prop := u_admit i
    -- 出处 NPL-12：auto(i) ⟺ admit(i)——进得了册才敢自动判（甲第六节 NPL-12 新式子）。
def needs_human (i : SId) : Prop := ¬ u_admit i
    -- 出处 NPL-13：needs_human(i) ⟺ ¬admit(i)——没挂载进不了册的交人（甲第六节 NPL-13）。
def human (i j : SId) : Prop := ¬ u_admit i ∨ ¬ u_admit j
    -- 出处 NPL-10：human(i, j) ⟺ ¬admit(i) ∨ ¬admit(j)（甲第六节 NPL-10 新读法）。

-- ── 判重与合并 ──────────────────────────────────────────────────────────────
def dup (i j : SId) : Prop := (u_admit i ∧ u_admit j) ∧ id_of i = id_of j
    -- 出处 NPL-02：dup(i, j) ⟺ admit(i) ∧ admit(j) ∧ id_of(i) = id_of(j)（合取左嵌套，与公式渲染同形）。
def coexist (i j : SId) : Prop := (u_admit i ∧ u_admit j) ∧ ¬ dup i j
    -- 出处 NPL-08：coexist(i, j) ⟺ admit(i) ∧ admit(j) ∧ ¬dup(i, j)（合取左嵌套，与公式渲染同形）。
def merge (i j : SId) : Prop := dup i j
    -- 出处 NPL-09：merge(i, j) ⟺ dup(i, j)。
def suspect (i j : SId) : Prop := sig i = sig j ∧ ¬ dup i j
    -- 出处 NPL-07：suspect(i, j) ⟺ sig(i) = sig(j) ∧ ¬dup(i, j)。

-- ── 登记册 ──────────────────────────────────────────────────────────────────
def Registry : List SId := []
    -- 出处：signature.toml Registry : set id。成员是运行时状态；本模型取固定空表，
    -- NPL-14 只断言「存下来 ⟺ 在册」这条关系本身。
def stored (r : SId) : Prop := r ∈ Registry
    -- 出处 NPL-14：stored(r) ⟺ r ∈ Registry。

-- ── 权限判值与取严 ──────────────────────────────────────────────────────────
def deny : SVerdict := .deny
    -- 出处 NPL-17：三档判值之一（禁止）。
def ask : SVerdict := .ask
    -- 出处 NPL-17：三档判值之一（询问）。
def allow : SVerdict := .allow
    -- 出处 NPL-17：三档判值之一（允许）。
def perm_verdict (r : SId) : SVerdict := r.verdict
    -- 出处：signature.toml perm_verdict : id -> verdict；NPL-17。
def stricter_of : SVerdict → SVerdict → SVerdict
  | .deny, _ => .deny
  | _, .deny => .deny
  | .ask, _ => .ask
  | _, .ask => .ask
  | .allow, .allow => .allow
    -- 出处 NPL-17 附注「冲突按禁止＞询问＞允许取严」：全序 deny > ask > allow 的取大。
def perm_conflict (r s : SId) : Prop := r.verdict ≠ s.verdict
    -- 出处：signature.toml perm_conflict : id -> id；模型读法「两处判值不同即冲突」。
def decided_by (r s : SId) : SVerdict :=
  stricter_of (perm_verdict r) (perm_verdict s)
    -- 出处 NPL-17：conflict 时取两者中更严的一档（本模型无条件取严——取严不会放宽）。
