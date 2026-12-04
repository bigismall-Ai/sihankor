/-
  models/anchor.lean —— 锚点代数（anchor-algebra）定义层：ANC-04／ANC-08。

  这是本册两条公式级证明共用的唯一符号落地处：证明文件本身只写 theorem，不重复
  定义（检查命令由 py/formula_link.py 把本文件前置到证明文件再交给 lean）。
  每个 def 头部注出处：模型书条文号 ＋ 符号表类型（core/law/signature.toml）。

  模型边界（必须先读）：
    · core/law/sorts.toml 的 id／verdict／evidence 是不透明种类。本模型把 id 取作
      Nat（有限编号，只为可判等）；verdict 取三构造子归纳类型（收下／退回／隔离
      ——这正对应 ANC-04「只有三值」的条文）；evidence 取带种类标签的记录。
    · ANC-04 证的是**取值面闭集**：判定函数 anchor.verdict 的陪域就是三构造子类型，
      故任何输入都落在三值之一。verdict 的取值算法不属于本条内容；本模型用
      `anc % 3` 取三值（非恒常函数，三个构造子都取得到），定理对任何
      `SId → SVerdict` 都成立。证法是三构造子穷举（cases），不是定义平铺。
    · ANC-08 证的是**证据分型闭集**：证据件在模型里带一个四值种类标签，ekind 按标签
      投影成 id；四个常量取互不相同的编号（0／1／2／3），ekind 不是恒常函数。
      证法是四构造子穷举（cases），不是把 ekind 定义成常函数。
    · 本模型不建 anchor.verdict 的判定算子 D(L) 内部（φ／ε 五查）、也不建证据引用
      表 anchor.eps.refs——ANC-01／02／03／05／06／09／10 仍登记 assumed。
  零 import（核心档，承 RUL lean-semantic-tier §二①）。
-/

set_option autoImplicit false

-- ── 种类（core/law/sorts.toml：id／verdict／evidence） ──────────────────────
abbrev SId : Type := Nat
    -- sorts.toml id：名字；本模型取有限编号（只为可判等，不抽取运行时分配器）。

inductive SVerdict : Type where
  | accept
  | reject
  | quarantine
  deriving DecidableEq, Repr
    -- sorts.toml verdict「三档之一」：收下／退回／隔离。三构造子即 ANC-04 的闭集。

-- ── 判定三值（ANC-04） ─────────────────────────────────────────────────────
def anchor.accept : SVerdict := SVerdict.accept
    -- 出处：signature.toml anchor.accept : verdict（零元常量，判定三值之收下）。
def anchor.reject : SVerdict := SVerdict.reject
    -- 出处：signature.toml anchor.reject : verdict（判定三值之退回）。
def anchor.quarantine : SVerdict := SVerdict.quarantine
    -- 出处：signature.toml anchor.quarantine : verdict（判定三值之隔离）。

def anchor.verdict (anc : SId) : SVerdict :=
  match anc % 3 with
  | 0 => SVerdict.accept
  | 1 => SVerdict.reject
  | _ => SVerdict.quarantine
    -- 出处：signature.toml anchor.verdict : id -> verdict——统一判定 D(L) 的取值面。
    -- 模型边界：取值算法不属于 ANC-04 的内容；用 `% 3` 取三值（非恒常函数），
    -- 本条证的是「陪域只有三值」，对任何 SId → SVerdict 都成立。

-- ── 证据分型（ANC-08） ─────────────────────────────────────────────────────
inductive EKind : Type where
  | proof
  | check
  | trace
  | stat
  deriving DecidableEq, Repr
    -- 证据种类四值闭集（ANC-08 条文本身）。

structure SEvidence where
  kind : EKind
  name : SId
  deriving Repr
    -- sorts.toml evidence：一份证据件；本模型取「种类标签＋名字」。

def anchor.ekind (e : SEvidence) : SId :=
  match e.kind with
  | EKind.proof => 0
  | EKind.check => 1
  | EKind.trace => 2
  | EKind.stat => 3
    -- 出处：signature.toml anchor.ekind : evidence -> id——证据件的种类取值函数。
    -- 模型边界：按标签投影成互不相同的编号（非恒常函数）；不是把 ekind 定义成
    -- 四个常量之一来凑公式。

def anchor.ekind.proof : SId := 0
    -- 出处：signature.toml anchor.ekind.proof : id（种 kind 之证明）。
def anchor.ekind.check : SId := 1
    -- 出处：signature.toml anchor.ekind.check : id（种 kind 之检查）。
def anchor.ekind.trace : SId := 2
    -- 出处：signature.toml anchor.ekind.trace : id（种 kind 之轨迹）。
def anchor.ekind.stat : SId := 3
    -- 出处：signature.toml anchor.ekind.stat : id（种 kind 之统计）。
