/-
  models/lease-evolution-common.lean —— lease／evolution-control 两书的公共类型层。

  为什么单独一件：两本生成式都使用 SId／SContent／SClaim；公共符号只在这里定义一次。
  各书定义件只落本书符号，py/formula_link.py 按链接件 preludes 的次序把公共层与
  书内层原样拼到同一份 Lean 输入（零 import 核心档，不依赖 .olean 搜索路径）。

  模型边界：
    · SId 取 Nat，只为让闹钟编号有可判等的具体落地；不抽取运行时 id 分配器。
    · SContent 取一条通用记录：payload 供回测比较；租约字段供 LSE-14 的取消前快照。
      这是两书公式共用的类型具体化，不声称运行时 content 真是这个结构。
    · LeaseState 逐字取 core/law/lease-policy.toml [states].closed_set 六态。
  零 import、零 axiom、零 sorry。
-/

set_option autoImplicit false

abbrev SId : Type := Nat
    -- sorts.toml id：名字；本模型用有限编号承接。

abbrev SClaim : Type := List Char
    -- sorts.toml claim：一条待验说法；本模型取文本表。

inductive LeaseState : Type where
  | sealed
  | active
  | stale
  | expired
  | returned
  | cancelled
  deriving Repr
    -- 出处：core/law/lease-policy.toml [states].closed_set。

structure SContent where
  payload  : List Char
  commits  : List SClaim
  clean    : Bool
  stopped  : Bool
  state    : LeaseState
  deriving Repr
    -- payload：EVC-04 的后测／冻结预期比较输入。
    -- commits／clean／stopped／state：LSE-14 的取消前事实快照。
