/-
  models/context.lean —— 上下文管理（context）定义层（U2 context 批，2026-12-04）。

  这是 context 书公式级证明共用的唯一符号落地处：证明文件本身只写 theorem，
  不重复定义（检查命令由 py/formula_link.py 把本文件前置到证明文件再交给 lean）。
  每个 def 头部注出处：模型书条文号 ＋ 符号表（core/law/signature.toml）类型
  ＋（有实现时）py/ 落点。

  本批落四条（T0 侦察 §2.3 归 (a) 的四条：CTX-06／07／23／28）：
    · CTX-06 摘要保引用   —— Content 的记录模型：摘要的 refs 是原文 refs 的掩码子列，
                             故 refs ⊆ refs(original) 是构造的后果（不是加前提）。
    · CTX-07 交接不扩权   —— 一轮交接（父→子）的构造模型：子上下文 = 父上下文按
                             掩码裁留 ++ 显式共享；故 child ⊆ parent ∪ shared。
    · CTX-23 凡逐出必标类 —— 逐出登记过闸（why 标签 ∈ 闭集，闭集取
                             core/law/context-kinds.toml [dropped_why].closed 六值）；
                             故 dropped → labeled ∧ why ∈ W。
    · CTX-28 注入槽位声明 —— 入选登记过闸（declared_slot ∧ slot_of ∈ slots）；
                             故 selected → declared_slot ∧ slot_of ∈ slots。

  模型边界（必须先读）：
    · core/law/sorts.toml 把 content 记作不透明种类；本模型把「一条内容」实现为
      归纳类型 Content：原文（raw：名字标签＋引用集＋槽位）或摘要（digest：标签＋
      原文＋引用掩码＋槽位）。摘要的引用集**按掩码从原文引用里挑**（maskFilter），
      所以摘要不可能引用原文没有的内容——这是构造，不是前提。
    · 内容名以 tag（String）为主键；「同一条内容」的判定在模型里取 tag 相等
      （sorts.toml 的 content 是不透明种类，没有可判等；照 ledger 先例如实声明）。
    · CTX-07 只建**一轮一次交接**（父 a → 子 b，时刻 t）；其他代理／其他时刻的
      上下文取空（不在本条公式取值面）。交接要求父子不同代理（ne），这是「交接」
      一词的自然模型边界，不是公式外的前提（见 Handoff.ne 注）。
    · CTX-23 的 dropped_why_closed＝context-kinds@10 的 [dropped_why].closed 六值（逐字落成本件
      dropWhys）；逐出登记带 why 标签、过闸时该标签必须在闭集内；数据件改闭集
      须同批改此处并重跑证明。
    · CTX-28 的 context_slots_closed 取 core/law/context-slots.toml 的候选 0..20
      种类序槽位（待用户签）；selected 的登记闸查 declared_slot 与 slot_of ∈ 该闭集。
      同类多节共享种类序槽位、槽内按 id 排序；不是渲染去向，也不是每小节唯一序号。
    · 公式级证的是本 Lean 模型的构造算术，不是运行时 py/context_assembler.py 的
      refinement：装配器的执法路径与模型门（evictOK／admitOK）逐行一致未证，
      照既有先例如实声明。
  零 import（核心档，承 RUL lean-semantic-tier §二①）。
-/

set_option autoImplicit false

-- ── 内容与小节（core/law/sorts.toml：content；signature.toml：
--    ctx.refs : content -> set content、summary : content、original : content -> content、
--    slot_of : content -> count、declared_slot : content） ─────────────────────────
/-- 一条内容：原文（raw）或摘要（digest）。

    raw   ：名字标签 tag、引用集 refs、注入槽位 slot、槽位已声明标志 slotDecl。
    digest：摘要标签、原文 src、引用掩码 mask（按位从 src.refs 挑，不许新增）、
            注入槽位 slot、槽位已声明标志 slotDecl。
    摘要只从原文引用里挑引用——`ctx.refs (digest …) = maskFilter mask src.refs`，
    CTX-06「摘要保引用」因此是构造的后果。 -/
inductive Content where
  | raw (tag : String) (refs : List Content) (slot : Nat) (slotDecl : Bool)
  | digest (tag : String) (src : Content) (mask : List Bool) (slot : Nat)
      (slotDecl : Bool)

/-- 签名档 content 种类在本模型里的落地名（公式渲染面用的类型名）。 -/
abbrev SContent : Type := Content

/-- 引用掩码：maskFilter mask xs 取 xs 中 mask 为 true 的那些位（短的截断、长的忽略）。

    模型读法：摘要把原文的引用列表逐位打勾，只保留打勾的项——**不可能新增引用**。
    CTX-06 的证明就是这条「掩码子列 ⊆ 原列」。 -/
def maskFilter : List Bool → List Content → List Content
  | [], _ => []
  | _, [] => []
  | true :: bs, x :: xs => x :: maskFilter bs xs
  | false :: bs, _ :: xs => maskFilter bs xs

/-- 掩码子列的成员仍是原列成员（CTX-06 的主引理；对 mask 归纳、对 xs 归纳）。 -/
theorem mem_maskFilter (ms : List Bool) (xs : List Content) (x : Content) :
    x ∈ maskFilter ms xs → x ∈ xs := by
  induction ms generalizing xs with
  | nil =>
      intro h
      cases xs <;> simp [maskFilter] at h
  | cons b bs ih =>
      cases xs with
      | nil =>
          intro h
          simp [maskFilter] at h
      | cons y ys =>
          cases b with
          | true =>
              simp only [maskFilter]
              intro h
              rw [List.mem_cons] at h
              rcases h with heq | hmem
              · rw [heq]; exact List.Mem.head _
              · exact List.Mem.tail _ (ih ys hmem)
          | false =>
              simp only [maskFilter]
              intro h
              exact List.Mem.tail _ (ih ys h)

/-- 映射成员的原像成员（自证版，避开 Quot.sound 的库引理；只吃 propext）。 -/
theorem mem_map_of_mem' {α β : Type} (f : α → β) :
    ∀ {a : α} {l : List α}, a ∈ l → f a ∈ l.map f
  | _, [], h => by simp at h
  | a, x :: xs, h => by
      rcases List.mem_cons.mp h with rfl | hmem
      · exact List.Mem.head _
      · exact List.Mem.tail _ (mem_map_of_mem' f hmem)

/-- 内容的标签投影（raw／digest 都带 tag）。 -/
def tagOf : Content → String
  | .raw tag _ _ _ => tag
  | .digest tag _ _ _ _ => tag

/-- 内容的引用集：原文取自身 refs；摘要取原文 refs 的掩码子列。 -/
def Content.refs : Content → List Content
  | .raw _ rs _ _ => rs
  | .digest _ src mask _ _ => maskFilter mask src.refs

/-- ctx.refs：内容携带的引用集（summary 只带原文引用的掩码子列）。 -/
def ctx.refs : Content → List Content := Content.refs

/-- original：内容的原文。原文的原文取自身（重建同一条 raw）；摘要的原文是 src。 -/
def original : Content → Content
  | .raw tag rs sl d => .raw tag rs sl d
  | .digest _ src _ _ _ => src

/-- summary：这条内容是摘要（digest 构造子）。原文不是摘要。 -/
def summary : Content → Prop
  | .raw _ _ _ _ => False
  | .digest _ _ _ _ _ => True

/-- 槽位声明标志投影（raw／digest 都带）。 -/
def slotDeclOf : Content → Bool
  | .raw _ _ _ d => d
  | .digest _ _ _ _ d => d

/-- slot_of：内容声明的注入槽位（raw／digest 都带）。 -/
def slot_of : Content → Nat
  | .raw _ _ sl _ => sl
  | .digest _ _ _ sl _ => sl

/-- declared_slot：槽位是否已声明（标志为 true）。 -/
def declared_slot (s : Content) : Prop := slotDeclOf s = true

-- ── 代理标识（core/law/sorts.toml：id） ─────────────────────────────────────
/-- 代理标识：id 种类在不透明名下；本模型用自然数承接（只用于区分代理）。 -/
abbrev SId : Type := Nat

-- ── 交接（CTX-07：handoff(a, b, t) → ctx(b,t) ⊆ ctx(a,t) ∪ shared(a,b)） ─────
/-- 一轮交接：父代理 pa 把上下文交给子代理 pb（时刻 tt）。

    pctx／shctx／cctx 是父上下文、明借清单、子上下文；mask 是裁留掩码。
    built 是**构造方程**：子上下文＝父上下文按掩码裁留 ++ 明借清单——交接操作
    只做「裁」与「明借」，不新增；CTX-07 的包含关系由它推出（不是写进它）。 -/
structure Handoff where
  pa : SId
  pb : SId
  tt : Nat
  pctx : List Content
  shctx : List Content
  cctx : List Content
  mask : List Bool
  ne : pa ≠ pb
    -- 交接是「交给子代理」：父子不同代理（模型边界；同代理自交接不在本条取值面）。
  built : cctx = maskFilter mask pctx ++ shctx

/-- 世界里的那一轮交接（值不在模型内展开；CTX-07 对任意 Handoff 成立）。 -/
opaque theHandoff : Handoff :=
  { pa := 0, pb := 1, tt := 0, pctx := [], shctx := [], cctx := [], mask := [],
    ne := by decide, built := by simp [maskFilter] }

/-- ctx：代理 a 在时刻 t 的上下文。本模型只建一轮交接：子代理取 cctx、
    父代理取 pctx、其余取空。 -/
def ctx (a : SId) (t : Nat) : List Content :=
  if t = theHandoff.tt then
    if a = theHandoff.pb then theHandoff.cctx
    else if a = theHandoff.pa then theHandoff.pctx
    else []
  else []

/-- shared：父→子的显式共享清单（其他有向对取空）。 -/
def shared (a b : SId) : List Content :=
  if a = theHandoff.pa ∧ b = theHandoff.pb then theHandoff.shctx else []

/-- handoff：这轮交接恰好发生在（父 a、子 b、时刻 t）——交接操作发生的事实。 -/
def handoff (a b : SId) (t : Nat) : Prop :=
  a = theHandoff.pa ∧ b = theHandoff.pb ∧ t = theHandoff.tt

-- ── 逐出（CTX-23：dropped(s,t) → labeled(s) ∧ why(s) ∈ dropped_why_closed） ───────────────────
/-- 逐出为什么的闭集标签：逐字取 core/law/context-kinds.toml [dropped_why].closed
    （context-kinds@10 面，六值）。数据件改闭集，本件同批改并重跑证明。 -/
def dropWhyTags : List String :=
  [ "over-share", "over-count", "over-total", "duplicate-identical",
    "cold-evidence", "cold-summary-over-share" ]

/-- 逐出 why 闭集（公式里的 dropped_why_closed）：闭集标签逐条打成的标准内容（为什么的正文取标签）。 -/
def dropWhys : List Content := dropWhyTags.map fun t => .raw t [] 0 false

/-- 公式 dropped_why_closed 的落地名：逐出 why 闭集（symbol_map dropped_why_closed → dropped_why_closed）。 -/
def dropped_why_closed : List Content := dropWhys

/-- 闭集标签在册 ⇒ 其标准内容在 dropped_why_closed 内（CTX-23 的桥；定义层两处同源）。 -/
theorem mem_dropWhys_of_tag {t : String} (h : t ∈ dropWhyTags) :
    (Content.raw t [] 0 false) ∈ dropped_why_closed := by
  unfold dropped_why_closed dropWhys
  exact mem_map_of_mem' (fun t => Content.raw t [] 0 false) h

/-- 一次逐出申请：小节名标签、时刻、标类 why 的标签（内容由标签在闭集内构造）。 -/
structure Eviction where
  secTag : String
  t : Nat
  whyTag : String

/-- 逐出闸：why 标签必须在闭集里（越界即拒——CTX-23 的执法面；闭集住数据件）。 -/
def evictOK (e : Eviction) : Bool := decide (e.whyTag ∈ dropWhyTags)

/-- 过闸落下来的逐出登记（不过闸的申请不落账）。 -/
def evictionsFrom (es : List Eviction) : List Eviction := es.filter evictOK

/-- 世界里的逐出申请流水（值不在模型内展开）。 -/
opaque theEvictions : List Eviction := []

/-- 条目的标类内容：把 why 标签打成标准内容（与 dropWhys 同构造）。 -/
def Eviction.whyContent (e : Eviction) : Content := .raw e.whyTag [] 0 false

/-- 逐出登记的标类投影（小节名标签表）。 -/
def labelsFrom (es : List Eviction) : List String :=
  (evictionsFrom es).map (fun e => e.secTag)

/-- dropped：小节 s 在时刻 t 被逐出——过闸登记里有它。 -/
def dropped (s : Content) (t : Nat) : Prop :=
  ∃ e, e ∈ evictionsFrom theEvictions ∧ e.secTag = tagOf s ∧ e.t = t

/-- labeled：小节 s 带逐出标类——过闸登记的标类表里有它的名字。 -/
def labeled (s : Content) : Prop := tagOf s ∈ labelsFrom theEvictions

/-- why：小节 s 的逐出标类——过闸登记里第一条命中它的条目的 why 内容；
    没有命中则退回自身。 -/
def why (s : Content) : Content :=
  (evictionsFrom theEvictions).foldr
    (fun e acc => if e.secTag = tagOf s then e.whyContent else acc) s

/-- 折叠版 why 规格：对任意逐出登记表，命中条目存在则结果是某条命中条目的标类内容。 -/
theorem foldr_why_spec (s d : Content) (es : List Eviction) :
    (∃ e, e ∈ es ∧ e.secTag = tagOf s) →
    ∃ e', e' ∈ es ∧ e'.secTag = tagOf s ∧
      es.foldr (fun e acc => if e.secTag = tagOf s then e.whyContent else acc) d
        = e'.whyContent := by
  induction es with
  | nil =>
      rintro ⟨e, he, _⟩
      simp at he
  | cons x xs ih =>
      rintro ⟨e, he, htag⟩
      by_cases hx : x.secTag = tagOf s
      · refine ⟨x, List.Mem.head _, hx, ?_⟩
        rw [List.foldr_cons]
        simp [hx]
      · have he' : e ∈ xs := by
          rcases List.mem_cons.mp he with rfl | hmem
          · exact absurd htag hx
          · exact hmem
        rcases ih ⟨e, he', htag⟩ with ⟨e', he'x, htag', hval⟩
        refine ⟨e', List.Mem.tail _ he'x, htag', ?_⟩
        rw [List.foldr_cons]
        simp only [hx, ite_false]
        exact hval

/-- why 的规格：只要过闸登记里有命中条目，why 就是某条命中条目的标类内容。 -/
theorem why_spec (s : Content)
    (h : ∃ e, e ∈ evictionsFrom theEvictions ∧ e.secTag = tagOf s) :
    ∃ e', e' ∈ evictionsFrom theEvictions ∧ e'.secTag = tagOf s ∧
      why s = e'.whyContent :=
  foldr_why_spec s s (evictionsFrom theEvictions) h

-- ── 入选（CTX-28：selected(s,t) → declared_slot(s) ∧ slot_of(s) ∈ context_slots_closed） ─────
/-- 候选槽位源表：逐字取 core/law/context-slots.toml 的 0..20 种类序（待用户签）。 -/
def contextSlotOrders : List Nat :=
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]

/-- context_slots_closed：公式里的 0 元闭集常量（symbol_map 同名桥）。 -/
def context_slots_closed : List Nat := contextSlotOrders

/-- 源表成员 ⇒ 公式常量成员（CTX-28 的桥；换常量值会当场破坏本定理）。 -/
theorem mem_context_slots_closed_of_order {n : Nat} (h : n ∈ contextSlotOrders) :
    n ∈ context_slots_closed := by
  simpa [context_slots_closed]

/-- 一次入选申请：小节本体与时刻。 -/
structure Candidate where
  sec : Content
  t : Nat

/-- 槽位在闭集内的布尔查表（自证版，避开库里的 Decidable 成员实例带 Quot.sound）。 -/
def hasNat (n : Nat) : List Nat → Bool
  | [] => false
  | m :: ms => m.beq n || hasNat n ms

/-- 查表说在，则真在（CTX-28 的桥；只吃 propext）。 -/
theorem hasNat_sound (n : Nat) : ∀ l : List Nat, hasNat n l = true → n ∈ l
  | [], h => by simp [hasNat] at h
  | m :: ms, h => by
      cases hm : m.beq n with
      | true =>
          have he : m = n := Nat.eq_of_beq_eq_true hm
          rw [← he]
          exact List.Mem.head _
      | false =>
          simp [hasNat, hm] at h
          exact List.Mem.tail _ (hasNat_sound n ms h)

/-- 入选闸：小节必须已声明槽位，且槽位在本轮闭集内（CTX-28 的执法面）。 -/
def admitOK (c : Candidate) : Bool :=
  decide (slotDeclOf c.sec = true) && hasNat (slot_of c.sec) contextSlotOrders

/-- 世界里的入选申请流水（值不在模型内展开）。 -/
opaque theCandidates : List Candidate := []

/-- admitted：这次申请过闸了（在流水里 ∧ 闸通过）。 -/
def admitted (c : Candidate) : Prop := c ∈ theCandidates ∧ admitOK c = true

/-- selected：小节 s 在时刻 t 入选——过闸登记里有它。 -/
def selected (s : Content) (t : Nat) : Prop :=
  ∃ c, admitted c ∧ c.sec = s ∧ c.t = t

-- ── 模型非退化见证（证明面另有；此处在定义层留两条构造实例，说明谓词不空转） ──
/-- 一条具体的原文实例：标签 body、无引用、槽位 0、已声明。 -/
def sampleRaw : Content := .raw "body" [] 0 true

/-- 一条具体的摘要实例：原文 sampleRaw，掩码 [true,false] 只留首条引用。 -/
def sampleDigest : Content :=
  .digest "sum" sampleRaw [true, false] 0 true

example : summary sampleDigest := trivial

example : declared_slot sampleDigest := rfl

example : ctx.refs sampleDigest ⊆ ctx.refs (original sampleDigest) := by
  intro x hx
  exact mem_maskFilter [true, false] sampleRaw.refs x hx
