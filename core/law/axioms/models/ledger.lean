/-
  models/ledger.lean —— 活页账簿（ledger）定义层（C-ledger 批，2026-12-04；
  S2 PGL-03 真证批补写入路径模型，2026-12-04）。

  这是 ledger 书公式级证明共用的唯一符号落地处：证明文件本身只写 theorem，
  不重复定义（检查命令由 py/formula_link.py 把本文件前置到证明文件再交给 lean）。
  每个 def 头部注出处：模型书条文号 ＋ 符号表类型 ＋（有实现时）py/ 落点。

  模型边界（必须先读）：
    · core/law/sorts.toml 把 id 记作不透明种类；本模型把「一页」实现为记录 Page
      （语义身份、决定哈希、检查点头／检查点页／控制页三个标志，外加创建序号
      seqV）。公式里的 `set id` 按签名档渲染成 `List SId`，与 py/page_ledger
      的页序列同构。
    · `nodup`／`union` 取 py/page_ledger/dag.py:241 `union` 的「按页号查重并集」
      最小读法：同号去重、不增不删。同号异字节即抛是执法面错误路径，不在本模型
      正命题取值面内（照 TID-06／B1 PGL-04 先例如实声明）。
    · 写入路径模型（本批新增，PGL-03 真证用）：账本从一个创世页 L.origin 开始，
      每次追加一页 Entry（页号 ＋ 父页集合）必须过 stepOK 闸——页号不曾在册、
      父集非空、每个父都必须已在册且其创建序号严格小于新页序号。run L 是把这个
      闸折到 L.steps 上的结果。于是「父先于子」不是假设，而是写入路径的闸；
      ancestor 是父关系的传递闭包，沿创建序号严格递减，故自达不可能
      （writepath_closed，证明见 PGL-03.lean）。
    · `Pg`／`parents`／`ancestor`／`genesis` 是「那个账本」的符号：本模型用
      opaque ledgerModel : Ledger 承接「运行时账体」（值不在模型内展开），
      Pg＝该账本页集合、parents/ancestor/genesis 由同一个 run ledgerModel 导出。
      PGL-03 证的是「按本写入路径构造出来的账本」页页有父、父都在册、无环；
      不是「任意页集合都无环」。PGL-09／14 仍只作定义式链接，不证页图算法。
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
  seqV      : Nat         -- 创建序号（写入路径模型的良构见证；PGL-03）
  deriving DecidableEq, Repr
    -- sorts.toml id：一个对象的名字。本模型取「一页＝一条记录」（见头注模型边界）。

abbrev SId : Type := Page
    -- signature.toml 的 id 种类在本模型里的落地；公式的 set id → List SId。

/-- 把一段字符表打成一个只带语义身份字段的页（供 sid／dh 返回值用）。 -/
def tag (s : List Char) : SId :=
  { sidV := s, dhV := [], ckheadV := false, ckptV := false, controlV := false, seqV := 0 }
    -- 模型读法：id 上的身份/哈希值仍用 id 种类表示（签名档 id -> id），
    -- 故把字符表包回一页；相等性由记录相等给出。

-- ── 写入路径模型（PGL-03 真证面） ───────────────────────────────────────────
/-- 一次「追加一页」的登记项：页号与创建时登记的父页号集合。 -/
structure Entry where
  page : SId
  parents : List SId
  deriving Repr

/-- 账本的写入路径：一个创世页 ＋ 一串追加申请。 -/
structure Ledger where
  origin : SId
  steps : List Entry
  deriving Repr

/-- 页序列投影（创建顺序）。 -/
def ids (E : List Entry) : List SId := E.map Entry.page

/-- 按页号查登记项（不在册返 none）。 -/
def lookup (E : List Entry) (q : SId) : Option Entry :=
  E.find? (fun e => decide (e.page = q))

/-- 按页号查页号本身（给 Ranked 不变式用）。 -/
def pageAt (E : List Entry) (q : SId) : Option SId :=
  (lookup E q).map Entry.page

/-- parents(p)：页 p 创建时登记的父集合；不在册页取空集（公式只量化 p ∈ Pg）。 -/
def parentsOf (E : List Entry) (p : SId) : List SId :=
  match lookup E p with
  | some e => e.parents
  | none => []

/-- count：页集合的基数（本模型按页序列长度读）。 -/
def count (s : List SId) : Nat := s.length

/-- ancestor：父关系的传递闭包（严格祖先，不含自身）。 -/
inductive Anc (E : List Entry) : SId → SId → Prop where
  | step {a b : SId} : a ∈ parentsOf E b → Anc E a b
  | trans {a b c : SId} : Anc E a b → Anc E b c → Anc E a c

/-- 追加闸：页号不曾在册 ∧ 父集非空 ∧ 每个父都在册且创建序号更小。 -/
def stepOK (acc : List Entry) (st : Entry) : Bool :=
  !(decide (st.page ∈ ids acc)) && !(st.parents.isEmpty) &&
    st.parents.all (fun q =>
      match lookup acc q with
      | some e => decide (e.page.seqV < st.page.seqV)
      | none => false)

/-- 一次追加：过闸才落册（append-only 的写入路径语义）。 -/
def append (acc : List Entry) (st : Entry) : List Entry :=
  if stepOK acc st then acc ++ [st] else acc

/-- 初始态：只有一个创世页，无父。 -/
def seed (L : Ledger) : List Entry :=
  [{ page := L.origin, parents := [] }]

/-- 把一串追加申请折到初始态上（不过闸的申请被拒，账本不变）。 -/
def run (L : Ledger) : List Entry :=
  L.steps.foldl append (seed L)

/-- 序不变式：每条已登记父边的父页创建序号严格小于子页（构造闸的直接后果）。 -/
def Ranked (E : List Entry) : Prop :=
  ∀ e ∈ E, ∀ q ∈ e.parents,
    ∃ q', pageAt E q = some q' ∧ q'.seqV < e.page.seqV

/-- 闭包不变式：任何已登记父页都在册。 -/
def ParentsInScope (E : List Entry) : Prop :=
  ∀ e ∈ E, ∀ q ∈ e.parents, q ∈ ids E

/-- 创世唯一性：在册页若父集为空，则它就是创世页。 -/
def GenesisOnlyEmpty (L : Ledger) (E : List Entry) : Prop :=
  ∀ e ∈ E, e.parents = [] → e.page = L.origin

/-- 创世页无父：在册页若页号等于创世页，则父集为空。 -/
def OriginEmpty (L : Ledger) (E : List Entry) : Prop :=
  ∀ e ∈ E, e.page = L.origin → e.parents = []

/-- 写入路径的全部不变式。 -/
structure WF (L : Ledger) (E : List Entry) : Prop where
  ranked : Ranked E
  scope : ParentsInScope E
  gOnlyEmpty : GenesisOnlyEmpty L E
  originMem : L.origin ∈ ids E
  originEmpty : OriginEmpty L E

-- ── 列表小工具（只用加法 Aux 引理，避开 List.all_eq_true 等带 Quot.sound 的核引理）──
theorem all_true_elim {l : List SId} {f : SId → Bool} (h : l.all f = true) :
    ∀ q ∈ l, f q = true := by
  induction l with
  | nil => intro q hq; cases hq
  | cons x xs ih =>
      intro q hq
      rw [List.all_cons, Bool.and_eq_true] at h
      rcases List.mem_cons.mp hq with rfl | hq'
      · exact h.1
      · exact ih h.2 q hq'

-- ── 小工具：按页号查登记项 ──────────────────────────────────────────
theorem lookup_some_mem {E : List Entry} {q : SId} {e : Entry}
    (h : lookup E q = some e) : e ∈ E := by
  unfold lookup at h
  exact List.mem_of_find?_eq_some h

theorem lookup_page {E : List Entry} {q : SId} {e : Entry}
    (h : lookup E q = some e) : e.page = q := by
  unfold lookup at h
  have := List.find?_some h
  simpa using this

theorem lookup_of_mem {E : List Entry} {q : SId} {e : Entry}
    (he : e ∈ E) (hp : e.page = q) : ∃ e', lookup E q = some e' := by
  induction E with
  | nil => cases he
  | cons x xs ih =>
      by_cases hx : x.page = q
      · exact ⟨x, by simp [lookup, hx]⟩
      · rcases List.mem_cons.mp he with rfl | hmem
        · exact absurd hp hx
        · obtain ⟨e', he'⟩ := ih hmem
          exact ⟨e', by simpa [lookup, hx] using he'⟩

theorem lookup_of_mem_ids {E : List Entry} {p : SId} (h : p ∈ ids E) :
    ∃ e, lookup E p = some e ∧ e.page = p := by
  induction E with
  | nil => cases h
  | cons x xs ih =>
      rw [show ids (x :: xs) = x.page :: ids xs by simp [ids]] at h
      rcases List.mem_cons.mp h with hp | hp
      · have hxp : x.page = p := hp.symm
        exact ⟨x, by unfold lookup; exact List.find?_cons_of_pos (by simp [hxp]), hxp⟩
      · by_cases hx : x.page = p
        · exact ⟨x, by unfold lookup; exact List.find?_cons_of_pos (by simp [hx]), hx⟩
        · obtain ⟨e, he, hpe⟩ := ih hp
          refine ⟨e, ?_, hpe⟩
          unfold lookup
          rw [List.find?_cons_of_neg (by simp [hx])]
          exact he

-- ── 开闸读数 ────────────────────────────────────────────────────────
theorem stepOK_true {acc : List Entry} {st : Entry} (h : stepOK acc st = true) :
    st.page ∉ ids acc ∧ st.parents ≠ [] ∧
      ∀ q ∈ st.parents, ∃ e, lookup acc q = some e ∧ e.page.seqV < st.page.seqV := by
  unfold stepOK at h
  rw [Bool.and_eq_true, Bool.and_eq_true] at h
  obtain ⟨⟨h1, h2⟩, h3⟩ := h
  have h1' : st.page ∉ ids acc := by
    have h1'' : decide (st.page ∈ ids acc) = false := by simpa using h1
    exact decide_eq_false_iff_not.mp h1''
  have h2' : st.parents ≠ [] := by
    have h2'' : st.parents.isEmpty = false := by simpa using h2
    exact List.isEmpty_eq_false_iff.mp h2''
  have h3' : ∀ q ∈ st.parents, ∃ e, lookup acc q = some e ∧ e.page.seqV < st.page.seqV := by
    intro q hq
    have hp := all_true_elim h3 q hq
    cases hq' : lookup acc q with
    | none =>
        rw [hq'] at hp
        simp at hp
    | some e =>
        refine ⟨e, rfl, ?_⟩
        rw [hq'] at hp
        exact of_decide_eq_true hp
  exact ⟨h1', h2', h3'⟩

-- ── 追加一页保不变式 ────────────────────────────────────────────────
theorem mem_ids_of_mem {E : List Entry} {e : Entry} (he : e ∈ E) : e.page ∈ ids E := by
  induction E with
  | nil => cases he
  | cons x xs ih =>
      rw [show ids (x :: xs) = x.page :: ids xs by simp [ids]]
      rcases List.mem_cons.mp he with rfl | hmem
      · exact List.mem_cons_self ..
      · exact List.mem_cons_of_mem _ (ih hmem)

theorem lookup_append_left {acc : List Entry} {st : Entry} {q : SId} {e : Entry}
    (h : lookup acc q = some e) : lookup (acc ++ [st]) q = some e := by
  induction acc with
  | nil => simp [lookup] at h
  | cons x xs ih =>
      simp only [List.cons_append]
      by_cases hx : x.page = q
      · have hx' : List.find? (fun e => decide (e.page = q)) (x :: xs) = some x :=
          List.find?_cons_of_pos (by simp [hx])
        have hxe : x = e := by
          unfold lookup at h
          rw [hx'] at h
          exact Option.some.inj h
        subst hxe
        unfold lookup
        exact List.find?_cons_of_pos (by simp [hx])
      · have h' : List.find? (fun e => decide (e.page = q)) xs = some e := by
          unfold lookup at h
          rw [List.find?_cons] at h
          have hdec : decide (x.page = q) = false := by simp [hx]
          rw [hdec] at h
          exact h
        unfold lookup
        rw [List.find?_cons]
        have hdec : decide (x.page = q) = false := by simp [hx]
        rw [hdec]
        exact ih h'

theorem pageAt_append_left {acc : List Entry} {st : Entry} {q q' : SId}
    (h : pageAt acc q = some q') : pageAt (acc ++ [st]) q = some q' := by
  unfold pageAt at *
  cases hacc : lookup acc q with
  | none => simp [hacc] at h
  | some e =>
      rw [hacc] at h
      rw [lookup_append_left hacc]
      exact h

theorem pageAt_append_of_lookup {acc : List Entry} {st : Entry} {q : SId} {e : Entry}
    (h : lookup acc q = some e) : pageAt (acc ++ [st]) q = some e.page := by
  unfold pageAt
  rw [lookup_append_left h]
  rfl

theorem WF_append {L : Ledger} {acc : List Entry} (hw : WF L acc) {st : Entry}
    (hok : stepOK acc st = true) : WF L (acc ++ [st]) := by
  obtain ⟨hrank, hscope, hgen, horig, hempty⟩ := hw
  obtain ⟨_hnotmem, hne, hparents⟩ := stepOK_true hok
  refine ⟨?_, ?_, ?_, ?_, ?_⟩
  · intro e he q hq
    rcases List.mem_append.mp he with he1 | he2
    · obtain ⟨q', hq', hlt⟩ := hrank e he1 q hq
      exact ⟨q', pageAt_append_left hq', hlt⟩
    · have hest : e = st := by simpa using he2
      subst hest
      obtain ⟨e', he', hlt⟩ := hparents q hq
      exact ⟨e'.page, pageAt_append_of_lookup he', hlt⟩
  · intro e he q hq
    rw [show ids (acc ++ [st]) = ids acc ++ [st.page] by simp [ids]]
    rcases List.mem_append.mp he with he1 | he2
    · exact List.mem_append_left _ (hscope e he1 q hq)
    · have hest : e = st := by simpa using he2
      subst hest
      obtain ⟨e', he', _⟩ := hparents q hq
      refine List.mem_append_left _ ?_
      rw [← lookup_page he']
      exact mem_ids_of_mem (lookup_some_mem he')
  · intro e he hpar
    rcases List.mem_append.mp he with he1 | he2
    · exact hgen e he1 hpar
    · have hest : e = st := by simpa using he2
      subst hest
      exact absurd hpar hne
  · rw [show ids (acc ++ [st]) = ids acc ++ [st.page] by simp [ids], List.mem_append]
    exact Or.inl horig
  · intro e he hpage
    rcases List.mem_append.mp he with he1 | he2
    · exact hempty e he1 hpage
    · have hest : e = st := by simpa using he2
      subst hest
      exact absurd (hpage.symm ▸ horig) _hnotmem

theorem WF_seed (L : Ledger) : WF L (seed L) := by
  refine ⟨?_, ?_, ?_, ?_, ?_⟩
  · intro e he q hq
    simp only [seed, List.mem_singleton] at he
    subst he
    simp at hq
  · intro e he q hq
    simp only [seed, List.mem_singleton] at he
    subst he
    simp at hq
  · intro e he hpar
    simp only [seed, List.mem_singleton] at he
    subst he
    rfl
  · simp [seed, ids]
  · intro e he hpage
    simp only [seed, List.mem_singleton] at he
    subst he
    rfl

theorem WF_foldl (L : Ledger) (steps : List Entry) (acc : List Entry)
    (hw : WF L acc) : WF L (steps.foldl append acc) := by
  induction steps generalizing acc with
  | nil => simpa using hw
  | cons st rest ih =>
      simp only [List.foldl]
      by_cases hok : stepOK acc st = true
      · have hsame : append acc st = acc ++ [st] := by
          unfold append
          simp [hok]
        rw [hsame]
        exact ih (acc ++ [st]) (WF_append hw hok)
      · have hsame : append acc st = acc := by
          unfold append
          simp [hok]
        rw [hsame]
        exact ih acc hw

theorem WF_run (L : Ledger) : WF L (run L) := by
  unfold run
  exact WF_foldl L L.steps (seed L) (WF_seed L)

-- ── 祖先沿创建序号严格递增 ──────────────────────────────────────────
theorem pageAt_self {E : List Entry} {q : SId} (h : q ∈ ids E) : pageAt E q = some q := by
  obtain ⟨e, he, hp⟩ := lookup_of_mem_ids h
  unfold pageAt
  rw [he]
  exact congrArg some hp

theorem anc_rank {L : Ledger} {E : List Entry} (hw : WF L E) :
    ∀ {a b : SId}, Anc E a b → a.seqV < b.seqV := by
  intro a b h
  induction h with
  | @step a b hmem =>
      cases hb : lookup E b with
      | none =>
          unfold parentsOf at hmem
          rw [hb] at hmem
          simp at hmem
      | some eb =>
          have hmem' : a ∈ eb.parents := by
            unfold parentsOf at hmem
            rw [hb] at hmem
            exact hmem
          obtain ⟨q', hq', hlt⟩ := hw.ranked eb (lookup_some_mem hb) a hmem'
          have hq'a : q' = a := by
            have hself := pageAt_self (E := E) (q := a)
              (hw.scope eb (lookup_some_mem hb) a hmem')
            rw [hq'] at hself
            exact Option.some.inj hself
          have hbpage : eb.page = b := lookup_page hb
          rw [hq'a] at hlt
          rw [hbpage] at hlt
          exact hlt
  | @trans a b c _ _ ihab ihbc =>
      exact Nat.lt_trans ihab ihbc

theorem anc_not_self {L : Ledger} {E : List Entry} (hw : WF L E) {p : SId}
    (h : Anc E p p) : False := by
  have := anc_rank hw h
  exact Nat.lt_irrefl p.seqV this

-- ── 写入路径上的任意账本满足 PGL-03 的三合取 ─────────────────────────
theorem writepath_closed (L : Ledger) (p : SId) (hp : p ∈ ids (run L)) :
    ((count (parentsOf (run L) p) = 0 ↔ p = L.origin) ∧
      (∀ q : SId, q ∈ parentsOf (run L) p → q ∈ ids (run L))) ∧
      ¬ Anc (run L) p p := by
  have hw := WF_run L
  obtain ⟨e, he, hpage⟩ := lookup_of_mem_ids hp
  have hpar : parentsOf (run L) p = e.parents := by
    unfold parentsOf
    rw [he]
  refine ⟨⟨?_, ?_⟩, ?_⟩
  · constructor
    · intro hcnt
      have hempty : e.parents = [] := by
        rw [← hpar]
        exact List.length_eq_zero_iff.mp hcnt
      have heo : e.page = L.origin := hw.gOnlyEmpty e (lookup_some_mem he) hempty
      exact hpage.symm.trans heo
    · intro hgen
      have heo : e.page = L.origin := hpage.trans hgen
      have hempty : e.parents = [] := hw.originEmpty e (lookup_some_mem he) heo
      rw [hpar, hempty]
      rfl
  · intro q hq
    rw [hpar] at hq
    exact hw.scope e (lookup_some_mem he) q hq
  · exact anc_not_self hw

-- ── 账本符号（PGL-03／09／14 共用） ──────────────────────────────────
opaque ledgerModel : Ledger := { origin := tag [], steps := [] }
    -- 出处：signature.toml Pg : set id（账的页集合；PGL-01／03／14）。
    -- 模型读法：「那个账本」。值不在模型内展开（运行时账体是数据），
    -- 但它的构造类型就是上面的写入路径 Ledger；writepath_closed 对任意 L 成立，
    -- 故对 ledgerModel 成立。PGL-03 由此不再借助 acyclic 前提。

def Pg : List SId := ids (run ledgerModel)
def parents (p : SId) : List SId := parentsOf (run ledgerModel) p
def genesis (p : SId) : Prop := p = ledgerModel.origin
def ancestor (a b : SId) : Prop := Anc (run ledgerModel) a b

def sid (p : SId) : SId := tag p.sidV
    -- 出处：signature.toml sid : id -> id；py/page_ledger/page.py 的语义身份字段；PGL-09。
def dh (p : SId) : SId := tag p.dhV
    -- 出处：signature.toml dh : id -> id；py/page_ledger/page.py 的决定哈希字段；PGL-09。

-- ── 裁决关系（不透明，见头注模型边界） ──────────────────────────────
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
