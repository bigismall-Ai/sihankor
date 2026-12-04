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
    · prov 取公式首个词作钉版指纹的占位；cur 取全书一处固定「在架版本」——
      本册材料只有一份在架版本，故 cur 对 material 参数擦除。陈旧＝钉版 ≠ 现行
      这层定义关系可证；「material 是 form 自己那份材料」这层作用域不在本模型
      （公式把 material 渲染成自由变量，证明范围据此收窄，见 REPORT 第三节）。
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
  deriving DecidableEq, Repr
    -- 本模型自加的标签：区分视图句／溯源断言／符号声明（见头注模型边界）。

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

-- ── 陈旧判定（RT-05） ───────────────────────────────────────────────────────
def prov (form : List SClaim) : SContent :=
  (form.flatMap (fun c => c.words)).headD []
    -- 出处：signature.toml prov : ∀ α ∈ {id, set claim}. α -> content；RT-01／05。
    -- 模型边界：不建模哈希，取公式首个词作钉版指纹的占位（可计算、非恒定）。
def shelf : SContent := ['v', '1']
    -- 本册材料只有一份在架版本（模型边界；不建模多材料版本表）。
def cur (_ : SContent) : SContent := shelf
    -- 出处：signature.toml cur : content -> content；RT-05。
    -- 模型边界：对 material 参数擦除——公式把 material 渲染成自由变量，
    -- 本模型不建「form 对应哪份 material」的映射，故 cur 取全书固定在架版本。
def stale.test (form : List SClaim) : Prop := prov form ≠ shelf
    -- 出处：signature.toml stale.test : set claim -> Prop；RT-05「陈旧＝钉版 ≠ 现行」。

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
