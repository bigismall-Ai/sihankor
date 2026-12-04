/-
  models/lease.lean —— lease 书定义层（V1 批，2026-12-04）。

  本批只建 LSE-14 所需的取消转移模型；其余 (b) 条已由 X2 反例预检判 false，
  逐条登记在 links/ASSUMED.toml，不用定义凑公式。

  LSE-14 模型：
    · cancel(l) 不是“取消申请”，而是“账上存在一次成功取消事件”。
    · CancelEvent 携带取消前快照证明：零提交、干净、已停；并记录取消后的终态。
    · 因此定理要证的是成功取消事件自带的安全后条件，不是把 cancel 定义成右式。
  模型边界：事件表 theCancelEvents 取一条具体的安全样本，用于让 cancel 非恒真／非恒假；
  定理对任意能出现在该成功事件表里的 l 成立。运行时 py/lease.py 的 refinement 不在本批。
  公共类型只住 models/lease-evolution-common.lean；本件不重复定义。
-/

set_option autoImplicit false

-- ── LSE-14 符号落地 ───────────────────────────────────────────────────────
def object_state (l : SContent) : LeaseState := l.state
    -- 出处：signature.toml object_state : content -> state；LSE-14。

def lease.cancelled : LeaseState := .cancelled
    -- 出处：lease-policy.toml [states].closed_set 的 cancelled 终态。

def commits (l : SContent) : List SClaim := l.commits
    -- 出处：signature.toml commits : content -> set claim；LSE-14 取消前提交快照。

def count (xs : List SClaim) : Nat := xs.length
    -- 出处：signature.toml count : set claim -> count；本模型用列表长度。

def clean (l : SContent) : Prop := l.clean = true
    -- 出处：signature.toml clean : content -> Prop；LSE-14 取消前干净快照。

def stopped (l : SContent) : Prop := l.stopped = true
    -- 出处：signature.toml stopped : content -> Prop；LSE-14 取消前已停快照。

structure CancelEvent where
  lease : SContent
  zero_commits : count (commits lease) = 0
  clean_before : clean lease
  stopped_before : stopped lease
  cancelled_after : object_state lease = LeaseState.cancelled
    -- 一次成功取消的账事实：安全条件在取消前快照上成立，取消后为 cancelled 终态。

def sampleCancelledLease : SContent :=
  { payload := [], commits := [], clean := true, stopped := true, state := .cancelled }
    -- 非退化样本：唯一可通过取消闸的 (0,T,T) 快照。

def sampleCancelEvent : CancelEvent :=
  { lease := sampleCancelledLease
    zero_commits := rfl
    clean_before := rfl
    stopped_before := rfl
    cancelled_after := rfl }
    -- 具体成功事件；四个证明均由记录字段直接给出。

def theCancelEvents : List CancelEvent := [sampleCancelEvent]
    -- 世界里的成功取消事件表；本模型固定一份非空样本，不把 cancel 设成常真／常假。

def cancel (l : SContent) : Prop :=
  ∃ e ∈ theCancelEvents, e.lease = l
    -- 出处：LSE-14 左侧“成功取消”；不是取消申请，申请可能被安全闸拒绝。
