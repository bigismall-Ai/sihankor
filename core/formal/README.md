# core/formal/ —— 有界棋规（TLA+）试点件

**批51 的丁路线试点**：给探活收口闸族（墙钟到点强制交卷 LIV-05 ＋ 停滞闸
LIV-04 ＋ 不收敛收口 LIV-02）立第一个**有界 TLA+ 棋规**，用 TLC 摆棋两臂。

## 件清单

| 件 | 是什么 | 本批状态 |
|---|---|---|
| `closure-gate.tla` | 棋规本体（同一份棋规，差一个常量 `CheckAtRoundBoundary` 摆两臂） | **已写并经 TLC 跑通**（仓本位一字未动；TLC 运行形＝`tlc-b51/` 运行副本，见下） |
| `closure-gate-prefix.cfg` | **有牙臂**（`CheckAtRoundBoundary = FALSE`＝修复前行为） | **已跑**（批51尾款 2026-11-27，考场机 siinfer-si）：**Safety 被违反＋饿死反例** ✅ |
| `closure-gate-postfix.cfg` | **保险臂**（`CheckAtRoundBoundary = TRUE`＝修复后行为） | **已跑**（同上）：**界内全穷尽无反例** ✅ |

## TLC 两臂读数（批51尾款 2026-11-27 补跑，考场机 siinfer-si）

批51 时本批 rig 无 Java Runtime，两臂 TLC 停摆（jar 未下载；停摆口径的历史原文
见批51完工报告与归并单 out-b51-merge.md）。批51尾款在考场机 siinfer-si（**OpenJDK
21.0.13.1**，系统 Java，不用 docker；本地机无 Java 跑不了）补跑两臂——**已验**：
证据件＝`tlc-b51/run-manifest.md`（jar 双哈希／Java 版本／所设界／退出码／中途
失败尝试如实留档）。读数：

* **有牙臂（prefix，修复前行为）**：`Invariant Safety is violated` ＋完整饿死
  步骤序列——Init → ModelRound(clock=3) → **ModelRound(clock=6)**：clock=6
  已越过 Deadline=5 而 terminal 仍 "none"（墙钟检查只住宏步边界，宏步骤中途
  到点无终态），与 SR 154 实战确诊同形。**棋规有牙。**
* **保险臂（postfix，修复后行为）**：界内**全穷尽**（3 states generated,
  3 distinct, 0 left on queue）→ `No error has been found.`——「设了墙钟的
  会话，到点必出终态」在所设界内成立。
* 所设界＝两臂 cfg 常量（MaxTurns=4／RoundCost=3／Deadline=5／StallAfter=
  NonconvAfter=99），未另设界。
* 跑法有**两处机械形变**（如实记，都是批51未跑过 TLC 而未暴露的）：①TLA+
  要求文件名＝模块名，仓本位连字符件名进不了 TLC 解析器，运行目录放内容全同
  的 `ClosureGate.tla`；②TLC 的 INVARIANTS 槽只收状态谓词，仓本位三条性质带
  `[]` 包裹被拒，运行副本 `tlc-b51/ClosureGate-run-copy.tla` 仅去 5 行 `[]`
  包裹（diff 留痕＝`tlc-b51/run-copy.diff`，动作/常量/Init/Next/Spec/TypeOK
  一字未动）。**仓本位 spec 一字未动**——对表闸锚着 `Safety == [](...)` 形状，
  运行形修复候批57 定夺。
* 全部证据件（两臂 TLC 全日志＋饿死序列抽段＋运行档 run-manifest.md：jar 双
  哈希／Java 版本／所设界／退出码／中途失败尝试）在 **`tlc-b51/`**。

## 怎么跑（批51尾款实测可跑形）

```bash
# 运行形两要点：①文件名＝模块名（运行目录放 ClosureGate.tla）；②INVARIANTS
# 槽只收状态谓词（用 tlc-b51/ClosureGate-run-copy.tla 运行副本）。
# ① 有牙臂（修复前行为）：期望 **Invariant Safety is violated** ＋完整步骤序列
java -cp tla2tools.jar tlc2.TLC -config closure-gate-prefix.cfg ClosureGate.tla
# ② 保险臂（修复后行为）：期望 **No error has been found.**
#    （终态无后继系本模型有意设计，-deadlock 关死锁断言；不加会报模型死锁，
#     性质检查与穷举不受影响）
java -cp tla2tools.jar tlc2.TLC -deadlock -config closure-gate-postfix.cfg ClosureGate.tla
```

jar 来源（**上游官方发布**，批51尾款已下载并核哈希）：

* 版本：**v1.7.4**（The Xenophanes release；tlaplus 最新发布，核于
  `https://api.github.com/repos/tlaplus/tlaplus/releases/latest`；jar 内实测
  TLC2 Version 2.19 of 08 August 2024, rev 5a47802）
* URL：`https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar`
* 上游公布的 sha1（tla2tools.jar）：`bee4a54f3ee3d4afc347c3240ec2d9e93b075104`
  ——批51尾款实测 sha1 **逐字一致**；内容 sha256＝
  `936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88`
* 落位：`/srv/siagent/bench/tlc-b51/tla2tools.jar`（考场机；新料不入家目录）

## 纪律：件名 vs 模块名（TLA+ 硬要求）

TLA+ 要求**文件名＝模块名**，模块名不允许连字符（解析器直报 "File name does
not match the name of the top level module"）。据此本目录立两条纪律：

* **仓本位的连字符件名只作「仓内可读名」**：`closure-gate.tla` 的模块名是
  `ClosureGate`（见件内 `MODULE ClosureGate` 头注行）——连字符件名**不直接喂
  TLC**，它只作仓内可读锚点与对表闸锚。
* **喂 TLC 的件 stem 必须＝模块名**：运行副本在仓内以 `-run-copy` 后缀标记
  （`tlc-b51/ClosureGate-run-copy.tla`：去掉后缀后 stem＝`ClosureGate`＝模块
  名）；实际喂 TLC 时复制/重命名为模块名（`ClosureGate.tla`，见运行档
  `tlc-b51/run-manifest.md` §机械形变①）。带连字符的件名（含 `-run-copy` 后缀）
  **不得**直接喂 TLC。

机器断言＝`runtime/tests/test_b57_formal_run_copy.py`：扫 `core/formal/` 下所有
`.tla` 件——凡标为 TLC 输入的件（`-run-copy` 后缀）其 stem 去掉后缀后必须＝件内
声明的模块名；仓本位连字符件必须存在对应运行副本（缺件即红）。

## 纪律：运行副本是机械步骤（不留手工位）

运行副本**由机器生成**，不手抄：`core/formal/make_run_copy.py`（纯标准库）＝
仓本位 `closure-gate.tla` → `tlc-b51/ClosureGate-run-copy.tla`，两条机械规则：

* ①去 `[] (` 包裹：只动性质段（TypeOK 定义之后）的行——动作/常量/Init/Next/
  Spec/TypeOK 一字不动；命中处数必须恰为 5（与注记块所记「仅 5 行」相符）。
* ②在头部注释块之后插入**固定**的运行副本注记块——注记文字逐字复用
  `tlc-b51/run-copy.diff` 里已存的那段，不另起版本。

留痕＝`tlc-b51/run-copy.diff`（普通 diff 格式，非 unified）。字节对表闸＝
`runtime/tests/test_b57_formal_run_copy.py`（重跑生成件 ＝ 已落运行副本；
`diff` 输出 ＝ 已落 diff 留痕，逐字节）。

## 界限（如实）

TLC 是**有界**穷举——「界内无反例」**≠**数学定理。定理级证明走 Lean 证明层
（既有裁定方向），本试点**不混**。潮汐 THM 族不在本批（试点有效后再议另单）。

## 纪律归属

* 本 spec **不是册条**、**不走 intake**（登记册四态不收它）。
* 它受**对表纪律**管辖：spec↔码对表闸＝
  `runtime/tests/test_b51_formal_spec.py`（AST／结构断言：改 spec 或改码
  任一侧 → 红；闸自带负例自证「有牙」）。
* 本批只立 **spec↔码**；**spec↔册**（对 `core/law/liveness-policy.toml`
  阈值对表）待**批57** 把停滞闸三件收编入册后再扩（b57 已排对应考题）。

## 棋规与码的对应（spec↔码对表闸盯的就是这几处）

| 棋规侧 | 码侧 | 语义 |
|---|---|---|
| `CheckAtRoundBoundary = TRUE` | `sihruntime/engine.py`：`_run_agent` 的**模型轮边界**调 `self._round_guard_request()` | 宏步骤内部按模型轮边界服从墙钟 |
| `ModelRound` 里到点即落终态 | `engine.py`：`_abort_submitted()` → 落 `task.failed` | 到点＝交卷请求（走既有中止语义，不新造取消类别） |
| `CheckAtStep`（宏步边界） | `bench/runner.py`：工位层循环头的墙钟检查（**原有**，未动） | 宏步边界那处保留（修法是**补**不是搬） |
| `ForcedSubmitRule = "LIV-05"` | `bench/runner.py`：`WALL_FORCE_RULE = "LIV-05"` | 强制交卷的 rule 码两侧同名同值 |
| `StallRule = "LIV-04"` | `sihruntime/engine.py`：`GREEN_STALL_RULE = "LIV-04"` | 停滞闸 rule 码两侧同名同值 |
| `NonconvRule = "LIV-02"` | `sihruntime/engine.py`：`NONCONV_RULE = "LIV-02"` | 不收敛收口 rule 码两侧同名同值 |
| `terminal = "submitted"` | `bench/runner.py`：`session_forced_submit()` 读账 → `forced_submit` → `judged["forced_submit"]` | 到点＝**交卷**（judged 终态），不是 aborted 空账 |

## Rust 引擎 sihankor-tla（2026-12-12）

`engine/kernel` 里的 TLA+ **有界**模型检验器（`sihankor-tla` 命令面），只用标准库：显式状态广度优先穷举，逐状态查 INVARIANTS，发现反例即停并回溯**最短**步骤序列。

两臂（仓根下；先 `cd engine/kernel && cargo build --release --offline && cd ../..`）：

```
engine/kernel/target/release/sihankor-tla --spec core/formal/closure-gate.tla --config core/formal/closure-gate-prefix.cfg
engine/kernel/target/release/sihankor-tla --spec core/formal/closure-gate.tla --config core/formal/closure-gate-postfix.cfg
```

口径三条：①连字符件名不要求＝模块名（模块名只从 `---- MODULE X ----` 头取）；②不变式外层 `[]` **结构性**剥掉后按状态谓词查（剥完仍带时序联结词即 rc=2 报错）；③缺省**不报**死锁（终态无后继系本模型有意设计），`--check-deadlock` 才把「无后继状态」当反例报（rc=12）。

退出码 0／12／13／2：0＝界内无反例；12＝不变式被违反（或 `--check-deadlock` 命中）；13＝撞界未穷尽；2＝用法／语法／未支持构造（失败关闭）。

缺省状态上限 1,000,000 个 distinct（`--max-states N` 可覆盖）：撞界即末行 JSON 带 `bound_hit:true`、人读行写「撞界：界内未穷尽，不等于无反例」。有环状态图只展开每个唯一状态一次，必然终止。

界限照旧：有界穷举——「界内无反例」≠ 数学定理；本文件上面的 TLC 金标记录原样保留、一字未改。
