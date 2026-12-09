------------------------- MODULE ClosureGate -------------------------
(***************************************************************************)
(* 有界棋规：探活收口闸族（LIV-05 墙钟到点强制交卷／LIV-04 停滞闸／      *)
(* LIV-02 不收敛收口）——核心问题是「**墙钟检查住在哪一层**」。            *)
(*                                                                          *)
(* 病根（SR 154 实战确诊 2026-11-26，监工 sr3）：墙钟检查住在**宏步边界**  *)
(* （跑批层工位层循环头），而 `advance(max_steps=1)` 是**宏步骤**——一次     *)
(* 调用内部跑多个模型轮 → 检查只在宏步边界轮到 → 长会话整段饿死：         *)
(* astropy-17642 attempt1 自闭判 fail @11769s（超墙 63%）；R2 @8101s 走     *)
(* 外层 SIGTERM 取消通道——`--wall-budget 7200` 的「到点强制交卷」两次均未   *)
(* 触发。                                                                    *)
(*                                                                          *)
(* 两臂＝**同一份棋规，差一个常量** `CheckAtRoundBoundary`：              *)
(*   ① 有牙臂（FALSE）＝修复**前**行为：墙钟检查只住宏步边界 → Safety     *)
(*      **被违反** → TLC 必须摆出「饿死」反例（到点无终态）＋完整步骤序列。*)
(*      摆不出＝棋规机器没牙＝试点判失败（如实报，不得硬凑）。               *)
(*   ② 保险臂（TRUE）＝修复**后**行为：模型轮边界也查墙钟 → 有限界内 TLC  *)
(*      **无反例**（「设了墙钟的会话，到点必出终态」在界内成立）。           *)
(*                                                                          *)
(* 界限（如实）：TLC 是**有界**穷举——「界内无反例」≠数学定理；定理级证明   *)
(* 走 Lean 证明层（既有裁定方向），本试点不混。潮汐 THM 族不在本试点。     *)
(*                                                                          *)
(* 本件**不是册条**、不走 intake：它受**对表纪律**管辖（spec↔码对表闸：    *)
(* runtime/tests/test_b51_formal_spec.py）而非登记册四态。批57 把停滞闸     *)
(* 三件收编入册后，本 spec 再扩 spec↔册 对表。                              *)
(***************************************************************************)
(* ⚠️ 运行副本注记（批51尾款 2026-11-27，/srv/siagent/bench/tlc-b51/）：    *)
(* 本件与仓本位 closure-gate.tla（HEAD a143d44）的差异**只有**两处机械形变：*)
(* ① 文件名 ClosureGate.tla——TLA+ 要求文件名＝模块名，仓本位连字符件名     *)
(*    进不了 TLC 解析器；                                                    *)
(* ② Safety／RuleMatchesTerminal／ForcedSubmitCarriesSubmit 三条性质把      *)
(*    `[] (` 包裹改为 `(`——TLC 的 INVARIANTS 槽只收状态谓词（1.7.4 实测：   *)
(*    带 [] 报 "not a state predicate"）。等值性：[]P 对 Spec 全部行为成立  *)
(*    ⇔ P 对全部可达状态成立（TLC 逐状态查 invariant 即后者）。             *)
(* 动作、常量、Init/Next/Spec、TypeOK 一字未动；diff 留痕见运行档           *)
(* run-copy.diff。仓本位 spec 的运行形修复候批57 定夺（对表闸锚着           *)
(* `Safety == [](...)` 形状，本尾款单不越权改仓本位）。                      *)
(***************************************************************************)
EXTENDS Naturals, TLC

CONSTANTS
    CheckAtRoundBoundary,   \* TRUE＝模型轮边界也查墙钟（修复后）；FALSE＝只查宏步边界（修复前）
    MaxTurns,               \* 一个宏步骤内的模型轮数上限
    RoundCost,              \* 一个模型轮的墙钟代价（秒）
    Deadline,               \* 墙钟预算到点时刻（秒）
    StallAfter,             \* 停滞闸（LIV-04 侧）：连续无进展多少轮判停滞
    NonconvAfter,           \* 不收敛闸（LIV-02 侧）：同结果重复多少轮收口
    ForcedSubmitRule,       \* 强制交卷的 rule 码（码侧＝runner.WALL_FORCE_RULE＝"LIV-05"）
    StallRule,              \* 停滞闸的 rule 码（码侧＝engine.GREEN_STALL_RULE＝"LIV-04"）
    NonconvRule             \* 不收敛收口的 rule 码（码侧＝engine.NONCONV_RULE＝"LIV-02"）

VARIABLES
    turn,        \* 当前宏步骤内的模型轮计数
    clock,       \* 墙钟读数（秒）
    terminal,    \* 终态："none"／"submitted"／"stalled"／"nonconv"／"done"
    rule,        \* 终态所带的 rule 码（空串＝无）
    submitted,   \* 布尔：是否走了强制交卷路径（判卷出 judged 终态）
    steps        \* 已跑完的宏步骤数

vars == <<turn, clock, terminal, rule, submitted, steps>>

Init ==
    /\ turn = 0
    /\ clock = 0
    /\ terminal = "none"
    /\ rule = ""
    /\ submitted = FALSE
    /\ steps = 0

\* 一个模型轮（宏步骤**内部**的一轮）。
\* 修复后：墙钟检查与这一轮**同一步**完成（到点即落强制交卷，不留"到点无终态"
\* 的中间态）——这正是码侧「模型轮边界问一次交卷钩子」的对应。
ModelRound ==
    /\ terminal = "none"
    /\ turn < MaxTurns
    /\ clock' = clock + RoundCost
    /\ turn' = turn + 1
    /\ steps' = steps
    /\ IF CheckAtRoundBoundary /\ (clock + RoundCost >= Deadline)
          THEN /\ terminal' = "submitted"
               /\ rule' = ForcedSubmitRule
               /\ submitted' = TRUE
          ELSE /\ terminal' = terminal
               /\ rule' = rule
               /\ submitted' = submitted

\* 宏步边界的墙钟检查（修复前**只有**这一处；修复后两处都在）。
\* 修法不是"把这一处搬走"，而是**补**上模型轮边界那一处——两处并存。
CheckAtStep ==
    /\ terminal = "none"
    /\ turn = MaxTurns
    /\ clock >= Deadline
    /\ terminal' = "submitted"
    /\ rule' = ForcedSubmitRule
    /\ submitted' = TRUE
    /\ UNCHANGED <<turn, clock, steps>>

\* 宏步骤跑满（正常收卷）。
EndStep ==
    /\ terminal = "none"
    /\ turn = MaxTurns
    /\ clock < Deadline
    /\ terminal' = "done"
    /\ rule' = ""
    /\ submitted' = submitted
    /\ UNCHANGED <<turn, clock, steps>>

\* 停滞闸（LIV-04 侧）：连续无进展超阈 → 判停滞（终态 stalled；**不是**强制交卷）。
StallGate ==
    /\ terminal = "none"
    /\ turn >= StallAfter
    /\ terminal' = "stalled"
    /\ rule' = StallRule
    /\ UNCHANGED <<turn, clock, submitted, steps>>

\* 不收敛闸（LIV-02 侧）：同结果重复超阈 → 收口（终态 nonconv）。
NonconvGate ==
    /\ terminal = "none"
    /\ turn >= NonconvAfter
    /\ terminal' = "nonconv"
    /\ rule' = NonconvRule
    /\ UNCHANGED <<turn, clock, submitted, steps>>

Next ==
    \/ ModelRound
    \/ CheckAtStep
    \/ EndStep
    \/ StallGate
    \/ NonconvGate

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ turn \in Nat
    /\ clock \in Nat
    /\ steps \in Nat
    /\ submitted \in BOOLEAN
    /\ terminal \in {"none", "submitted", "stalled", "nonconv", "done"}
    /\ rule \in {"", ForcedSubmitRule, StallRule, NonconvRule}

(***************************************************************************)
(* 核心安全性质：**墙钟到点 ⇒ 必须有终态**（不许饿死）。                    *)
(*   有牙臂（CheckAtRoundBoundary = FALSE）：此性质**被违反** → TLC 摆出     *)
(*     「饿死」反例（检查被宏步骤饿死、到点无终态）＋完整步骤序列。          *)
(*   保险臂（= TRUE）：有限界内**无反例**。                                  *)
(***************************************************************************)
Safety == (clock >= Deadline => terminal # "none")

\* 终态带的 rule 码对得上（码↔spec 的跨侧锚：rule 码两侧同名同值）。
RuleMatchesTerminal ==
    /\ (terminal = "submitted" => rule = ForcedSubmitRule)
    /\ (terminal = "stalled" => rule = StallRule)
    /\ (terminal = "nonconv" => rule = NonconvRule)

\* 强制交卷路径必带「交卷」标记（判卷出 judged 终态——**不是** aborted 空账）。
ForcedSubmitCarriesSubmit ==
    (terminal = "submitted" => submitted)

=====================================================================
