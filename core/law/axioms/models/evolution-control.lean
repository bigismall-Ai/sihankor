/-
  models/evolution-control.lean —— evolution-control 书定义层（V1 批，2026-12-04）。

  本批只建 EVC-06 的定时器效果模型，并为 EVC-04 留一个“字段绑定版”定义式模型。
  EVC-04 原式因 post／frozen_expectation 在 formula_link 同 AST 渲染里是与 v 独立的
  自由参数，已登记 assumed；这里的 verdict_of 只读 backtestOf v 自己的字段，不能
  冒充原式证明（见 EVC-04.lean 的反例）。

  EVC-06 模型：
    · TriggerEffect 有 emit／start 两个构造子，start_run 不是常假。
    · theTriggerEffects 是一条具体效果账：定时器 1／2 只落 emit，另一来源 99 落 start。
    · timer_fire 只断言定时器 1／2 已触发；定理由效果账推出“投事件且不启 run”。
  模型边界：效果账是构造产物，不是对 py/evolution.py 的 refinement；本批不声称运行时
  每条路径都已抽取。公共类型只住 models/lease-evolution-common.lean。
-/

set_option autoImplicit false

-- ── EVC-04 字段绑定版（definitional，不计公式级）──────────────────────────
inductive SVerdict : Type where
  | pass
  | fail
  | unknown
  deriving Repr
    -- sorts.toml verdict：比较判值；本模型取过／不过／未知三档。

def compare (post expected : SContent) : SVerdict :=
  if post.payload = expected.payload then .pass else .fail
    -- 出处：signature.toml compare : content -> content -> verdict；按 payload 文本比较。

structure Backtest where
  id : SId
  post : SContent
  frozenExpectation : SContent
    -- 字段绑定版回测件：预期是 v 自己的字段，不是与原式 v 无关的自由参数。

def backtestOf : SId → Backtest
  | 0 =>
      { id := 0
        post :=
          { payload := ['x']
            commits := []
            clean := true
            stopped := true
            state := .sealed }
        frozenExpectation :=
          { payload := ['x']
            commits := []
            clean := true
            stopped := true
            state := .sealed } }
  | 1 =>
      { id := 1
        post :=
          { payload := ['x']
            commits := []
            clean := true
            stopped := true
            state := .sealed }
        frozenExpectation :=
          { payload := ['b','a','d']
            commits := []
            clean := true
            stopped := true
            state := .sealed } }
  | _ =>
      { id := 0
        post :=
          { payload := []
            commits := []
            clean := false
            stopped := false
            state := .expired }
        frozenExpectation :=
          { payload := []
            commits := []
            clean := false
            stopped := false
            state := .expired } }
    -- 非恒定查表：0／1 的预期不同，其余 id 取空件；用于证明字段绑定版只随 v 的字段变化。

def verdict_of (v : SId) : SVerdict :=
  compare (backtestOf v).post (backtestOf v).frozenExpectation
    -- 定义式：判值＝本回测件的后测值与其冻结预期比较；不证明预期在干预前冻结。

-- ── EVC-06 定时器效果账 ───────────────────────────────────────────────────
inductive TriggerEffect where
  | emit (id : SId)
  | start (id : SId)
  deriving Repr
    -- 触发效果两型：投事件／直接启 run；两构造子都保留，不砍支。

def theFiredTimers : List SId := [1, 2]
    -- 已触发的定时器样本（非空，且不是全域）。

def theTriggerEffects : List TriggerEffect :=
  [.emit 1, .emit 2, .start 99]
    -- 具体效果账：定时器 1／2 只投事件；99 由另一来源直接启 run，说明 start_run 非恒假。

def timer_fire (t : SId) : Prop := t ∈ theFiredTimers
    -- 出处：signature.toml timer_fire : id -> Prop；EVC-06。

def emit_event (t : SId) : Prop := TriggerEffect.emit t ∈ theTriggerEffects
    -- 出处：signature.toml emit_event : id -> Prop；EVC-06／08。

def start_run (t : SId) : Prop := TriggerEffect.start t ∈ theTriggerEffects
    -- 出处：signature.toml start_run : id -> Prop；EVC-06／08。
