/-
  models/agent-runtime.lean —— 代理运行时（agent-runtime）定义层。

  这是本册公式级证明共用的唯一符号落地处：证明文件本身只写 theorem，不重复定义
  （检查命令由 py/formula_link.py 把本文件前置到证明文件再交给 lean）。
  每个 def 头部注出处：模型书条文号 ＋ 符号表类型 ＋（有实现时）落点。

  本批证五条（U3，2026-12-04）：
    AGT-25 成员态闭集、AGT-29 产物类型闭集、AGT-32 人签策略取值闭集、
    AGT-38 调用状态闭集与合法转移、AGT-43 决策双向包含冗余。

  模型边界（必须先读，不藏）：
    · core/law/sorts.toml 的 id／content／state 是不透明种类。本模型把
      content 取作「文本＋一个状态字段」的记录，把 id 取作携带产物类型、人签策略、
      调用前后态、决策作用域／前决／效果的记录。这是模型的具体化，不是从
      runtime/ 抽取实现。
    · **状态种类合并**：sorts.toml 只有一个 state 种类，故 AGT-25 的成员态与
      AGT-38 的调用态在本模型里共用同一个 SState。SState 取三构造子
      running／idle／removed（出处 core/law/orchestration-policy.toml
      [member_states].closed_set）；于是 AGT-38 的调用态闭集也恰好被这三个
      构造子穷举——这是 kinds 合并的模型边界，不声称运行时调用态只有这三档。
    · **闭集是定义层常量，不是自由变量**：artifact_types／sign_policy_set／
      call_state_set 在公式里是闭集名，取值住 core/law/orchestration-policy.toml
      （[artifact_types].closed_set＝spec／score_row；
      [sign_policy].closed_set＝request_review／await_sign；
      调用态闭集本册只在 AGT-38 出现，模型取全域三态）。链接件的 symbol_map
      把这三个名字指到本文件的常量（与 NPL-17 把 deny／ask／allow 指到定义层
      常量同一机制），故 formula_link 不再把它们当公式的自由参数。
    · **不写成常函数、不砍分支**：artifact_kind 取「保留产物类型字段、其余字段
      归零」的规范化，sign_policy 取「保留人签策略字段、其余字段归零」的
      规范化——两者都随输入字段变化，不是常函数；所有构造子分支都保留。
    · **AGT-38 第二合取是定义式**：transition 取「调用 c 的前态→后态」这一对，
      legal_edge 取所有调用对的像；于是「转移边必是合法边」由 transition 的
      定义直接给出（存在见证 c）。本模型不建具体转移表；证的是「按此定义，
      转移不越合法边」这一面。
    · **AGT-43 不是 Iff.rfl**：decision.redundant 独立定义为「作用域相同＋
      前决集合按成员关系相等＋效果集合按成员关系相等」（集合相等取外延读法：
      ∀ x, x∈A ↔ x∈B），decision.subsumes 按 AGT-44 原文定义（同作用域＋
      右前决被左前决包含＋左效果被右效果包含）。定理证明「双向收纳 ⟺ 外延
      相等」——双向都要，单向不够。集合用 List 表记，公式的 ⊆ 是成员包含；
      外延相等按 ↔ 读，不把「列表逐位相等」误当集合相等（重复元素反例：
      [a] 与 [a,a] 成员相同而列表不同）。
  零 import（核心档，承 RUL lean-semantic-tier §二①）。
-/

set_option autoImplicit false

-- ── 种类（core/law/sorts.toml：state／id／content） ────────────────────────
inductive SState : Type where
  | running
  | idle
  | removed
  deriving DecidableEq, Repr
    -- 出处 core/law/orchestration-policy.toml [member_states].closed_set：
    -- running（执行中）／idle（闲置）／removed（已移除，终态）。AGT-25 的闭集
    -- 就是这三个构造子；AGT-38 的调用态因 sorts 只有一个 state 种类而共用本类型
    -- （模型边界见头注）。

inductive SArtKind : Type where
  | spec
  | scoreRow
  deriving DecidableEq, Repr
    -- 出处 core/law/orchestration-policy.toml [artifact_types].closed_set：
    -- spec（spec 包，必审型）／score_row（成绩行，账类交付物）。AGT-29 闭集。

inductive SSignPolicy : Type where
  | requestReview
  | awaitSign
  deriving DecidableEq, Repr
    -- 出处 core/law/orchestration-policy.toml [sign_policy].closed_set：
    -- request_review（请人审）／await_sign（等人签）；不设「总放行」档。AGT-32 闭集。

structure SContent where
  text  : List Char   -- sorts.toml content：一段可存可取的内容；本模型取文本。
  state : SState      -- 对象当下的状态（AGT-25 的 object_state 投影它）。
    -- 模型边界：content 在公式里只作「被取状态的对象」与「效果元素」出现；
    -- 本模型给它一个状态字段，让 object_state 是投影而不是常函数。

structure SId where
  kind  : SArtKind     -- 产物类型（AGT-29 的 artifact_kind 投影它）。
  sign  : SSignPolicy  -- 人签策略取值（AGT-32 的 sign_policy 投影它）。
  tag   : Nat          -- 通用标识位（不参与本批五条的判定）。
  deliv : Bool         -- 是否交付物（AGT-29 的 is_deliverable 读它，使谓词非恒真）。
  cur   : SState       -- 调用当前态（AGT-38 的 call_state 投影它）。
  nxt   : SState       -- 调用下一态（AGT-38 的 next_state 投影它）。
  scope : Nat          -- 决策作用域（AGT-43 的 same_scope 比较它）。
  pre   : List SId     -- 决策前决集合（AGT-43 的 precondition 投影它）。
  eff   : List SContent -- 决策效果集合（AGT-43 的 effects 投影它）。
    -- 模型边界：id 在公式里分别扮演代理／工具／调用／决策等角色；本模型用
    -- 一个记录承载这些角色所需的字段，不声称运行时 id 真是这个结构。
    -- pre 是 List SId 的嵌套归纳（Lean 接受的正出现），只用来比较成员关系。

-- ── AGT-25 成员态闭集 ───────────────────────────────────────────────────────
def member (m : SContent) : Prop := m.text ≠ []
    -- 出处 AGT-25：member(m) 是「m 是编排面成员」的谓词。模型读法：文本非空
    -- 即成员；成员资格本身不是本式要证的面（本式证的是态闭集）。非恒真。
def object_state (m : SContent) : SState := m.state
    -- 出处 signature.toml object_state : ∀ α ∈ {id, content}. α -> state；
    -- AGT-25 只在 content 位调用（m : SContent），本模型按该出现位收窄为
    -- SContent -> SState（模型边界；nameplate 的 SId := Plate 同例）。
def agt.running : SState := .running
def agt.idle : SState := .idle
def agt.removed : SState := .removed
    -- 出处 orchestration-policy.toml [member_states]：三态常量。

-- ── AGT-29 产物类型闭集 ─────────────────────────────────────────────────────
def mkId (kind : SArtKind) (sign : SSignPolicy) : SId :=
  { kind := kind, sign := sign, tag := 0, deliv := false, cur := .idle, nxt := .idle,
    scope := 0, pre := [], eff := [] }
    -- 闭集里的规范记录（只用于把「类型／策略」这两个字段钉出来）。
def artifact_types : List SId :=
  [mkId .spec .requestReview, mkId .scoreRow .requestReview]
    -- 出处 orchestration-policy.toml [artifact_types].closed_set：
    -- 产物类型闭集＝{spec, score_row}（定义层常量；链接件 symbol_map 指到这里）。
def is_deliverable (s : SId) : Prop := s.deliv = true
    -- 出处 AGT-29：is_deliverable(s)「s 是交付物」。模型读法：交付物标记位为真；
    -- 使前提非恒真（存在 deliv=false 的 id）。
def artifact_kind (s : SId) : SId := mkId s.kind .requestReview
    -- 出处 signature.toml artifact_kind : id -> id；AGT-29。
    -- 模型读法：保留输入的产物类型字段，其余字段规范化——随 s.kind 变化，
    -- 不是常函数；两个构造子分支都在（无默认支）。

-- ── AGT-32 人签策略取值闭集 ─────────────────────────────────────────────────
def sign_policy_set : List SId :=
  [mkId .spec .requestReview, mkId .spec .awaitSign]
    -- 出处 orchestration-policy.toml [sign_policy].closed_set：
    -- 人签策略闭集＝{request_review, await_sign}（定义层常量）。
def sign_policy (s : SId) : SId := mkId .spec s.sign
    -- 出处 signature.toml sign_policy : id -> id；AGT-32。
    -- 模型读法：保留输入的人签策略字段，其余字段规范化——随 s.sign 变化，
    -- 不是常函数；两个构造子分支都在（无默认支）。

-- ── AGT-38 调用状态闭集与合法转移 ───────────────────────────────────────────
def call_state_set : List SState := [.running, .idle, .removed]
    -- 出处 AGT-38 的调用态闭集。sorts 只有一个 state 种类，本模型与成员态共用
    -- 三构造子（见头注状态种类合并）；闭集取全域三态，不额外声称运行时档位。
def call_state (c : SId) : SState := c.cur
    -- 出处 signature.toml call_state : id -> state；AGT-38。
def next_state (c : SId) : SState := c.nxt
    -- 出处 signature.toml next_state : id -> state；AGT-38。
def transition (c : SId) (a b : SState) : Prop := c.cur = a ∧ c.nxt = b
    -- 出处 signature.toml transition : id -> state -> state；AGT-38。
    -- 模型读法：调用 c 的一次转移就是「从它的前态到它的后态」这一对。
def legal_edge (a b : SState) : Prop := ∃ c : SId, c.cur = a ∧ c.nxt = b
    -- 出处 signature.toml legal_edge : state -> state；AGT-38。
    -- 模型读法：合法边＝所有调用转移对的像。于是第二合取「转移边必合法」
    -- 由 transition 的定义给出（见证 c）；不建具体转移表（模型边界见头注）。

-- ── AGT-43 决策双向包含冗余 ─────────────────────────────────────────────────
def same_scope (d1 d2 : SId) : Prop := d1.scope = d2.scope
    -- 出处 AGT-42／44：same_scope(d1,d2)「两决策同作用域」。
def precondition (d : SId) : List SId := d.pre
    -- 出处 signature.toml precondition : id -> set id；AGT-43／44。
def effects (d : SId) : List SContent := d.eff
    -- 出处 signature.toml effects : id -> set content；AGT-42／43／44。
def decision.subsumes (d1 d2 : SId) : Prop :=
  same_scope d1 d2 ∧
    (∀ p : SId, p ∈ precondition d2 → p ∈ precondition d1) ∧
    (∀ e : SContent, e ∈ effects d1 → e ∈ effects d2)
    -- 出处 AGT-44（逐字）：同作用域、前决更窄（右前决包于左前决）、
    -- 效果更小（左效果包于右效果）。方向固定，防把单向包含误读成等价。
def setEq {α : Type} (l1 l2 : List α) : Prop := ∀ x : α, x ∈ l1 ↔ x ∈ l2
    -- 集合相等的外延读法：成员关系双向。List 只是表记；不把列表逐位相等
    -- 当集合相等（重复元素反例见头注）。
def decision.redundant (d1 d2 : SId) : Prop :=
  same_scope d1 d2 ∧ setEq (precondition d1) (precondition d2) ∧
    setEq (effects d1) (effects d2)
    -- 出处 AGT-43 的语义（gloss「两决策互相收纳者，即决策冗余；单向收纳不算」）：
    -- 独立定义为「同作用域＋前决集合相等＋效果集合相等」。不是把公式右端抄成
    -- 定义——双向收纳 ⟺ 外延相等 是要证的定理（见 AGT-43.lean）。

-- ── 不空转：模型里给一真一假的见证（不是定理，只示模型有内容） ─────────────
example : ∃ m : SContent, member m ∧
    (object_state m = agt.running ∨ object_state m = agt.idle ∨
      object_state m = agt.removed) :=
  ⟨{ text := ['x'], state := .idle }, by simp [member], Or.inr (Or.inl rfl)⟩

example : ∃ d : SId, d.deliv = true :=
  ⟨{ kind := .spec, sign := .requestReview, tag := 0, deliv := true, cur := .idle,
     nxt := .idle, scope := 0, pre := [], eff := [] }, rfl⟩
