# 批51尾款 TLC 两臂运行档（run manifest）

**跑的谁**：tlc-b51 尾款席（ZCode/GLM-5.3）　**日期**：2026-11-27
**在哪跑**：考场机 siinfer-si（Linux, Ubuntu），**系统 Java**＝OpenJDK
**21.0.13.1**（build 21.0.13.1+2-1-24.04.1-Ubuntu，`java -version` 实测；不用
docker）。**主仓基线**＝HEAD `a143d443396120b4bed0fafebb563a836ae32fe5`（开工
核对一致）。远端落位＝`/srv/siagent/bench/tlc-b51/`（家目录零写入；本地机无
Java，两臂无法在本地跑——与批51停摆口径一致）。

## jar（上游官方发布）

* 版本：**v1.7.4**（The Xenophanes release；TLC2 Version 2.19 of 08 August
  2024, rev 5a47802——jar 内实测）
* URL：`https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar`
* **sha1 ＝ `bee4a54f3ee3d4afc347c3240ec2d9e93b075104`**（与 core/formal/
  README.md 所记上游公布值**逐字一致**，核对通过；不符即停，未发生）
* **sha256 ＝ `936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88`**
* 远端落位：`/srv/siagent/bench/tlc-b51/tla2tools.jar`（2274532 字节）

## 所设界（bound）——全部来自仓本位两臂 cfg，未另设

| 常量 | 有牙臂 prefix | 保险臂 postfix | 义 |
|---|---|---|---|
| CheckAtRoundBoundary | FALSE | TRUE | 模型轮边界是否也查墙钟 |
| MaxTurns | 4 | 4 | 一个宏步骤内模型轮上限 |
| RoundCost | 3 | 3 | 一轮的墙钟代价（秒） |
| Deadline | 5 | 5 | 墙钟预算到点时刻（秒） |
| StallAfter / NonconvAfter | 99 / 99 | 99 / 99 | 停滞／不收敛闸阈（界内不可达＝两闸在界内不触发） |
| rule 码 | LIV-05 / LIV-04 / LIV-02 | 同左 | 强制交卷／停滞／不收敛（跨侧锚，与码侧同名同值） |

保险臂穷举读数：**3 states generated, 3 distinct states found, 0 states left
on queue**——界内状态空间全穷尽，「界内无反例」的「界内」即此（如实：界内
无反例 ≠ 数学定理，README 界限节照旧成立）。

## 两臂读数（各自结论）

* **有牙臂（prefix，修复前行为）**：`Error: Invariant Safety is violated.`
  ＋完整步骤序列（RC=12）。饿死反例＝Init → ModelRound(clock=3) →
  **ModelRound(clock=6)**：clock=6 已越过 Deadline=5 而 terminal 仍 "none"
  ——墙钟检查只住宏步边界（turn=MaxTurns 才轮到），宏步骤中途到点无终态，
  与 SR 154 实战确诊同形。轨迹全文见 `prefix-arm-tlc-full-log.txt`
  （抽段＝`prefix-arm-starvation-sequence.txt`）。**棋规有牙，试点不判失败。**
* **保险臂（postfix，修复后行为）**：`Model checking completed. No error has
  been found.`（RC=0，界内全穷尽）。反例轨迹＝无。

## 跑法（两处机械形变，如实记）

有牙臂：
```
cd /srv/siagent/bench/tlc-b51/run-prefix
java -cp ../tla2tools.jar tlc2.TLC -config closure-gate-prefix.cfg ClosureGate.tla
```
保险臂（加 `-deadlock`，见下）：
```
cd /srv/siagent/bench/tlc-b51/run-postfix
java -cp ../tla2tools.jar tlc2.TLC -deadlock -config closure-gate-postfix.cfg ClosureGate.tla
```

**机械形变①（文件名）**：TLA+ 要求文件名＝模块名（模块名不允许连字符），
仓本位 `closure-gate.tla` 进不了 TLC 解析器（实测报 "File name does not
match the name of the top level module"）。运行目录放**内容全同**的
`ClosureGate.tla`（md5 与仓本位逐字节同：6744456e…）。
README「怎么跑」节的命令行照抄跑不通，此为批51未跑过 TLC 而未暴露的机械
缺陷之一。

**机械形变②（运行副本 ClosureGate-run-copy.tla）**：TLC 的 INVARIANTS 槽只
收状态谓词——仓本位三条性质带 `[]` 时序包裹，实测报 "The invariant Safety
is not a state predicate (one with no primes or temporal operators)"。运行
副本把 `[] (` 包裹改为 `(`（**仅 5 行**，diff 留痕＝`run-copy.diff`；动作、
常量、Init/Next/Spec、TypeOK 一字未动）。等值性：`[]P` 对 Spec 全部行为成立
⇔ `P` 对全部可达状态成立（TLC 逐状态查 invariant 即后者）。**仓本位 spec
一字未动**——对表闸锚着 `Safety == [](...)` 形状，运行形修复候批57 定夺，
本尾款单不越权改仓本位。

**保险臂的 `-deadlock`**：本模型终态（submitted/stalled/nonconv/done）无后
继是**有意设计**（全部动作以 terminal="none" 为门），TLC 缺省把这种「到终态
无后继」报为模型死锁（第一次跑实测报 "Error: Deadlock reached."，该次
Safety/TypeOK/RuleMatchesTerminal/ForcedSubmitCarriesSubmit 四条性质在三态
上**全过**，死锁是模型形制不是性质违反）。`-deadlock` 是 TLC 对「模型含有意
终态」的标准开关，关的只是死锁断言，性质检查与穷举照旧全做。有牙臂不加此
旗（反例先于死锁出现，读数与 README 期望逐字一致）。

## 中途失败尝试（如实，不留哑账）

1. 首跑照 README 命令行（`closure-gate.tla`）：解析器拒文件名（缺陷①实测
   复现），日志未留档（被正式跑覆盖），发现过程如上。
2. 二跑（ClosureGate.tla 原样副本）：INVARIANTS 槽拒时序公式（缺陷②实测
   复现），日志未留档（同上）。
3. 运行目录初版类路径写错一层（`../../tla2tools.jar`）：ClassNotFoundException，
   即改 `../tla2tools.jar`。
4. `set -e` 脚本把有牙臂预期中的非零退出码当致命错误中断：改为显式收 rc。

## 证据件账（md5，逐件）

| 件 | md5 |
|---|---|
| ClosureGate-run-copy.tla（运行副本） | a4d52b810efc572593067114f8c7dd81 |
| run-copy.diff（副本↔仓本位差异留痕） | b177503bba149b5b7b015576367e7df0 |
| prefix-arm-tlc-full-log.txt（有牙臂 TLC 全 stdout/stderr） | 437ca38792db3bc69dade84781d9cfbe |
| postfix-arm-tlc-full-log.txt（保险臂 TLC 全 stdout/stderr） | 1d28bce9a24f496a359bf5ce132ae808 |
| prefix-arm-starvation-sequence.txt（饿死反例序列抽段） | 8b62792ce82432817e030b767d68a8bf |

远端同件（/srv/siagent/bench/tlc-b51/runs/ 与本目录）md5 逐件一致（拷贝后
复验）。远端另存：`spec/`（仓本位 4 件＋ClosureGate.tla 全同副本＋运行副本）、
`run-prefix/`、`run-postfix/`（各含运行副本＋对应 cfg）、`tla2tools.jar`。

## 退出码

* 有牙臂 RC=12（invariant violated）
* 保险臂 RC=0（no error found）
