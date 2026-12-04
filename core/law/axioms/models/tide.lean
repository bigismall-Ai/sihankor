/-
  models/tide.lean —— 潮汐册（tide-transaction）定义层：GRA-07／GRA-08／AUD-07。

  这是本册三条公式级证明共用的唯一符号落地处：证明文件本身只写 theorem，不重复
  定义（检查命令由 py/formula_link.py 把本文件前置到证明文件再交给 lean）。
  每个 def 头部注出处：模型书条文号 ＋ 符号表类型（core/law/signature.toml）。

  模型边界（必须先读）：
    · core/law/sorts.toml 的 id 是不透明种类。本模型取作 Nat（有限编号），只为
      让「图」「节点」有可判等的落地；不抽取运行时 id 分配器。
    · G／G_imp／G_orch／G_prov 在符号表里都是 `set id`（节点集，不是边集）。
      本模型把 G 按 GRA-01 的合成律取作三族节点集的并（`G := G_imp ++ G_orch
      ++ G_prov`），三族自身是 opaque 的运行时事实（本模型不建它们的生成器）。
    · 边关系 edge 来自 opaque 的边表 edgeRel——本模型不建图生成器，只保证
      「边是什么」是外生给定；cycle 的定义只依赖它，不依赖任何常函数。
    · cycle(G) 取 GRA-06 gloss 的标准读法：存在一条边 x→y，并且从 y 沿 G 内的
      节点与边能回到 x（非空闭路）。模型书的字面写法是 `y ∈ closure(G, x)`；
      本模型把 closure(G, x) 读作「能回到 x 的节点集」（gloss「绕回自己」），
      这是对同一条的读法选择，不改公式：GRA-07／08 都不直接量化 closure。
    · dag 取「有向无环图＝无环」的自然定义（dag G := acyclic G）。GRA-08 于是
      不是定义平铺：它要证三族无环由整图无环推出（cycle 对节点集单调）。
    · acyclic 按 GRA-07 的条文定义为 ¬cycle；AUD-07 的 idempotent 按条文定义
      为 after(x,x)=x。这两条因此是定义式定理（T0 侦察 §2.3 (a) 口径），不新增
      数学保证；after 的具体运算不属于本条内容，本模型取加法（非恒常函数），
      证明只用定义展开，不靠 after 的算法。
  零 import（核心档，承 RUL lean-semantic-tier §二①）。
-/

set_option autoImplicit false

-- ── 种类（core/law/sorts.toml：id） ─────────────────────────────────────────
abbrev SId : Type := Nat
    -- sorts.toml id：名字；本模型取有限编号（只为可判等，不抽取运行时分配器）。

-- ── 图与边（GRA-01／GRA-06） ────────────────────────────────────────────────
opaque edgeRel : List (SId × SId)
    -- 边关系的外生给定（运行时图生成器不在本模型内）。

def edge (x y : SId) : Prop := (x, y) ∈ edgeRel
    -- 出处：signature.toml edge : id -> id（谓词位）；GRA-06 的「有一条边 x→y」。

opaque G_imp : List SId
    -- 出处：signature.toml G_imp : set id；实现族节点集（外生运行时事实）。
opaque G_orch : List SId
    -- 出处：signature.toml G_orch : set id；编排族节点集。
opaque G_prov : List SId
    -- 出处：signature.toml G_prov : set id；血缘族节点集。

def G : List SId := G_imp ++ G_orch ++ G_prov
    -- 出处：GRA-01「G = G_imp ∪ G_orch ∪ G_prov」——整图节点集是三族的并。

-- ── 可达与成环（GRA-06／GRA-07） ───────────────────────────────────────────
inductive Reach (V : List SId) : SId → SId → Prop where
  | refl {x : SId} (hx : x ∈ V) : Reach V x x
  | step {x y z : SId} (hx : x ∈ V) (hy : y ∈ V) (he : edge x y)
      (hr : Reach V y z) : Reach V x z
    -- V 内的非空路径（每步的端点都在 V 内）。

def cycle (V : List SId) : Prop :=
  ∃ x : SId, x ∈ V ∧ ∃ y : SId, y ∈ V ∧ edge x y ∧ Reach V y x
    -- 出处：GRA-06──有一条边 x→y，且从 y 能沿 V 回到 x（非空闭路）。
    -- 模型边界：closure(V, x) 读作「能回到 x 的节点集」（gloss「绕回自己」）。

def acyclic (V : List SId) : Prop := ¬ cycle V
    -- 出处：GRA-07「acyclic(G) ⟺ ¬cycle(G)」——把条文改写成定义。

def dag (V : List SId) : Prop := acyclic V
    -- 出处：signature.toml dag : set id；有向无环图＝无环（自然定义）。

-- ── 连跑两遍（AUD-07） ─────────────────────────────────────────────────────
def after (x y : SId) : SId := x + y
    -- 出处：signature.toml after : id -> id -> id。具体运算不属于 AUD-07 的内容；
    -- 本模型取加法（非恒常函数），证明只用定义展开，不靠此算法。

def idempotent (x : SId) : Prop := after x x = x
    -- 出处：AUD-07「idempotent(x) ⟺ after(x,x)=x」——把条文改写成定义。

-- ── 辅助引理：cycle 对节点集单调（GRA-08 的承重件） ────────────────────────
theorem reach_mono {V W : List SId} (hsub : ∀ x : SId, x ∈ V → x ∈ W)
    {a b : SId} (h : Reach V a b) : Reach W a b := by
  induction h with
  | refl hx => exact Reach.refl (hsub _ hx)
  | step hx hy he _ ih => exact Reach.step (hsub _ hx) (hsub _ hy) he ih

theorem cycle_mono {V W : List SId} (hsub : ∀ x : SId, x ∈ V → x ∈ W)
    (h : cycle V) : cycle W := by
  rcases h with ⟨x, hx, y, hy, he, hr⟩
  exact ⟨x, hsub x hx, y, hsub y hy, he, reach_mono hsub hr⟩
