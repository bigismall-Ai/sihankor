# core/formal/ —— 有界棋规（TLA+）试点件

**批51 的丁路线试点**：给探活收口闸族（墙钟到点强制交卷 LIV-05 ＋ 停滞闸
LIV-04 ＋ 不收敛收口 LIV-02）立第一个**有界 TLA+ 棋规**，用 TLC 摆棋两臂。

## 件清单

| 件 | 是什么 | 本批状态 |
|---|---|---|
| `closure-gate.tla` | 棋规本体（同一份棋规，差一个常量 `CheckAtRoundBoundary` 摆两臂） | **已写**；**未经 TLC 验证**（本机无 Java Runtime） |
| `closure-gate-prefix.cfg` | **有牙臂**（`CheckAtRoundBoundary = FALSE`＝修复前行为） | **未跑**（缺 Java） |
| `closure-gate-postfix.cfg` | **保险臂**（`CheckAtRoundBoundary = TRUE`＝修复后行为） | **未跑**（缺 Java） |

## ⚠️ 如实口径（不得冒充已验证）

* **本批 rig 无 Java Runtime**（`java -version` → `Unable to locate a Java Runtime`；
  监工发车前亦已亲测同一结论）。按工单纪律**不擅自安装任何环境**（不装 JDK／
  不装 brew 包）。
* 因此：**TLC 摆棋两臂（有牙臂反例／保险臂无反例）＝本批停摆**；
  **TLA+ spec 撰写**与 **spec↔码对表闸**不依赖 Java，**已做**。
* **spec 未经 TLC 验证**——「棋规有没有牙」「界内有没有反例」两条读数**本批没有**。
  归并单若要这两条读数，须先备 Java 环境再跑（命令见下）。
* 本批**未下载** TLC jar（工单口径：jar 随「Java 可用」那一支落 rig 内；
  无 Java 时下载一个跑不了的 jar 只会污染仓面）。

## 怎么跑（备好 Java 之后）

```bash
# ① 有牙臂（修复前行为）：期望 **Invariant Safety is violated** ＋完整步骤序列
#    （Init → ModelRound×k：clock 越过 Deadline 而 terminal 仍为 "none"
#      ＝检查被宏步骤饿死、到点无终态）
java -cp tla2tools.jar tlc2.TLC -config closure-gate-prefix.cfg closure-gate.tla

# ② 保险臂（修复后行为）：期望 **No error has been found.**
java -cp tla2tools.jar tlc2.TLC -config closure-gate-postfix.cfg closure-gate.tla
```

jar 来源（**上游官方发布**，未下载、未核哈希——无 Java 故无 sha256）：

* 版本：**v1.7.4**（The Xenophanes release；tlaplus 最新发布，核于
  `https://api.github.com/repos/tlaplus/tlaplus/releases/latest`）
* URL：`https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar`
* 上游公布的 sha1（tla2tools.jar）：`bee4a54f3ee3d4afc347c3240ec2d9e93b075104`
* 下载后须记**内容 sha256** ＋落位（rig 内 `core/formal/`），由归并单定最终落位。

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
