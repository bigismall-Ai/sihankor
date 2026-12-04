/-
  models/roundtrip.lean —— 回溯闭合（roundtrip-closure）定义层。

  这是本册公式级证明共用的唯一符号落地处：证明文件本身只写 theorem，不重复定义
  （检查命令由 py/formula_link.py 把本文件前置到证明文件再交给 lean）。
  每个 def 头部注出处：模型书条文号 ＋ 符号表类型 ＋（有实现时）py/ 落点。

  模型边界（必须先读）：
    · core/law/sorts.toml 的 claim／content／id 是不透明种类。本模型把
      content 取作「一个词」（字符表），claim 取作「一句词组成的断言」并带一个
      三态标签（view／source／symbol）——这样「视图句」「溯源断言」「符号声明」
      三类在同一个 List SClaim 上可以区分，而公式的绑定类型不必改。
    · terms 取 AX-LEX 证书钉住的「机械切词」读法：把一句话展平成词表，
      对任何 claim 集一视同仁（不按标签分支）。
    · src／syms 按标签取子集：src 只留 source 句，syms 只留 symbol 句的词面。
    · form.of 取恒等（模型边界）：本模型把「一条视图记录」实现为「它的视图句
      与它对应的公式句（source／symbol 标签）在同一张表里」；form.of 投影出的
      公式部分由 src／syms 的标签筛出。本模型**不建视图渲染器与切词解析器**
      ——这正是 RT-03 只能登记 assumed 的原因（见 links/ASSUMED.toml）。
    · **RT-05 的材料作用域（S1 补条件批 2026-12-04）**：公式把材料写成
      `mat_of(form)`——「这份公式对应哪份材料」是公式自带的材料标签，不再是
      游离的自由变量 `material`。本模型给 claim 加两类元数据标签：
      `material` 句的词面＝这份公式认的材料，`mint` 句的词面＝铸成时记下的
      指纹；`mat_of`／`prov` 分别投影之。上一版曾把 `cur (_ : SContent) := shelf`
      写成常函数（把 material 参数擦掉）来凑等式——本版不许再走那条路：
      `cur` 取**内容寻址**读法（AX-HASH 的单射落地）——材料的当前指纹即其内容，
      故 `cur m := m`；它不是常函数，材料不同则当前指纹不同。
      `stale.test` 按公式定义成 `prov f ≠ cur (mat_of f)`，陈旧随「记下的指纹」
      与「材料现行内容」是否一致而变；文件末给一真一假两例，证明不空转。
  零 import（核心档，承 RUL lean-semantic-tier §二①）。
-/

set_option autoImplicit false

-- ── 种类（core/law/sorts.toml：content／claim／id） ─────────────────────────
abbrev SWord : Type := List Char
    -- sorts.toml content：一段内容；本模型取「一个词」（字符表）。
abbrev SContent : Type := SWord
    -- 符号表里 content 的位置（词、指纹）都由本类型落地。
abbrev SId : Type := List Char
    -- sorts.toml id：名字（本批不证 RT-11／RT-12，留给后续批）。

inductive SKind : Type where
  | view
  | source
  | symbol
  | material   -- RT-05：这份公式认的材料（词面＝材料内容／定位）
  | mint       -- RT-05：铸成时记下的指纹（词面＝prov(form)）
  deriving DecidableEq, Repr
    -- 本模型自加的标签：区分视图句／溯源断言／符号声明／材料／铸印（见头注模型边界）。

structure SClaim where
  words : List SWord   -- 出处 sorts.toml claim：一条断言；本模型取词表。
  kind  : SKind
  deriving Repr
    -- sorts.toml claim 的不透明读法在本模型的具体化（不是运行时抽取）。

-- ── 切词、符号、溯源 ────────────────────────────────────────────────────────
def terms (v : List SClaim) : List SContent := v.flatMap (fun c => c.words)
    -- 出处：signature.toml terms : set claim -> set content（term-set）；
    -- AX-LEX 证书钉住的「机械切词命中」读法：一句话展平成词表，不分标签。

def syms (f : List SClaim) : List SContent :=
  (f.filter (fun c => c.kind == SKind.symbol)).flatMap (fun c => c.words)
    -- 出处：signature.toml syms : set claim -> set content（sym-set）；
    -- 符号面＝symbol 标签句的词。

def src (f : List SClaim) : List SClaim :=
  f.filter (fun c => c.kind == SKind.source)
    -- 出处：signature.toml src : set claim -> set claim；
    -- 溯源断言集＝source 标签句（模型边界：不抽取运行时溯源表）。

def form.of (v : List SClaim) : List SClaim := v
    -- 出处：signature.toml form.of : set claim -> set claim（按视图取公式）；
    -- 模型边界：视图记录里内联着它的公式句，form.of 取恒等，公式部分由
    -- src／syms 的标签筛出；本模型不建视图→公式的独立映射（RT-03 卡在这里）。

-- ── 陈旧判定（RT-05）：材料作用域落地 ───────────────────────────────────────
def tagged (k : SKind) (f : List SClaim) : List SContent :=
  (f.filter (fun c => c.kind == k)).flatMap (fun c => c.words)
    -- 取某类标签句的全部词面（按表内序拼接前的词表）。

def mat_of (f : List SClaim) : SContent :=
  (tagged SKind.material f).flatten
    -- 出处：signature.toml mat_of : set claim -> content（S1 补条件批新增）；
    -- RT-05「这份公式对应哪份材料」。模型边界：材料身份不从运行时文件系统抽取，
    -- 而是公式自带的 material 标签句——把「公式↔材料」这层关系写进公式本体，
    -- 公式就不再需要游离的 material 自由变量。非恒常：标签词不同则结果不同。

def prov (f : List SClaim) : SContent :=
  (tagged SKind.mint f).flatten
    -- 出处：signature.toml prov : ∀ α ∈ {id, set claim}. α -> content（本册取
    -- set claim 读法）；RT-05／RT-01「公式铸成时记下的材料指纹」。模型边界：
    -- 指纹由 mint 标签句落地；本层不建哈希算法（RT-01 另卡在哈希模型）。

def cur (m : SContent) : SContent := m
    -- 出处：signature.toml cur : content -> content（材料架的当前指纹）；RT-05。
    -- 模型边界：内容寻址读法——材料的当前指纹即其内容（AX-HASH 的单射落地：
    -- 内容同则指纹同、内容异则指纹异）。这不是常函数：不同材料给不同指纹。
    -- 材料架的真实版本状态属运行时，本层不建模。

def stale.test (f : List SClaim) : Prop :=
  prov f ≠ cur (mat_of f)
    -- 出处：RT-05（S1 补条件批后的条文）：
    -- stale.test(form) ⟺ prov(form) ≠ cur(mat_of(form))。定义式落地，
    -- 证明见 core/law/axioms/RT-05.lean。

-- ── 炼过（RT-07） ───────────────────────────────────────────────────────────
def minted (m : SClaim) : Prop := ∃ f : List SClaim, m ∈ src f
    -- 出处：signature.toml minted : claim -> Prop；RT-07「被某条公式认作源料」。

-- ── 反例（机器核）：RT-03 在本模型下对任意视图不成立 ─────────────────────────
-- 这条 example 不是定理、不进证书：它把「视图里冒出材料和符号都没有的词」做成
-- 可判定的具体反例（与 py/witness/roundtrip-closure.toml 的 RC-14 同形），
-- 说明 RT-03 若要成立，缺的是「视图只由公式溯源与符号生成」这条渲染前提。
example : ¬ (∀ v : List SClaim, ∀ t : SContent,
    t ∈ terms v → t ∈ terms (src (form.of v)) ++ syms (form.of v)) := by
  intro h
  have hbad := h [⟨[['w', '3']], SKind.view⟩] ['w', '3'] (by decide)
  exact absurd hbad (by decide)

-- ── 非空转样例（机器核）：陈旧随「铸印」与「材料现行内容」是否一致而变 ───────
-- 这两条不是定理、不进证书；它们证明 RT-05 的模型既不是恒真也不是恒假，
-- 且 cur 不是常函数（换材料内容，判值就变）。
def freshForm : List SClaim :=
  [⟨[['m', 'a', 't', '1']], SKind.material⟩,
   ⟨[['m', 'a', 't', '1']], SKind.mint⟩]
def staleForm : List SClaim :=
  [⟨[['m', 'a', 't', '1']], SKind.material⟩,
   ⟨[['h', '2']], SKind.mint⟩]

example : ¬ stale.test freshForm := by
  unfold stale.test prov cur mat_of tagged
  decide
example : stale.test staleForm := by
  unfold stale.test prov cur mat_of tagged
  decide
