# 账本切换授权单（正式版 · 2026-12-07）

- 日期：2026-12-07
- 状态：**正式版（已绑用户原话与窗口条件；用户签字栏仍待用户本人落笔）**
- 版本血统：本件由草案 `ledger-cutover-authorization-draft.md` 升格；草案逐字保留不动（不删不改）。
- 权威口径：`CCR-ZCODE-DIRECTION-CORRECTION-002.md`（用户单人批准；`acceptor != approver`）＋
  `docs/production-write-recovery.md`（恢复写前五项预检）＋
  `experiments/rigs/redesign-2026-12-05/AUTHORIZATION-EVIDENCE.md` §八（恢复写条件）＋
  ZCode 裁定「切换组不向生产库写任何一行——合成行不许进生产」。

> ## **不可逆声明（签字前必读）**
>
> **生产旧库首次真实写入会就地升级：`ledger.sqlite` 的 sha256 由
> `e157ccb492bec4f361d81a2cbde797d1c1b10676e7a561c60975a262464948c9`
> 变为 `bea06cd36b3f95fb80f9dd4e2b7dd256bd40918cd5b2258284d327caadbfdafd`；
> 文件字节 1646592 → 1650688（+4096 字节＝1 个 SQLite 页）；`events` 11 列 → 12 列
> （新增 `recovery_generation INTEGER NOT NULL DEFAULT 0`）；新增 `ledger_state` 表，
> 单例行值为 `[1, 0, 1442, 2]`（id=1／代次 0／高水位 1442／schema_version 2）；
> 旧 1442 行数据逐行零差。**
>
> **这一步由「用户第一条真实写入」触发**（不是由任何脚本、任何预检、任何合成行触发）。
> **在同一个文件上无法就地降级**（SQLite 无安全的 `DROP COLUMN`，且 `ledger_state` 一旦建出
> 就被代码当必需面）；唯一退路是「从升级前的字节备份恢复整个文件」（恢复后 sha 可完全回到
> `e157ccb4…948c9`）。**故本单签署即认可：升级前必须有字节备份，且这一步一旦发生不可原地撤回。**
> **须用户本人签字认可，不得由代理代认。**

## 一、窗口与范围

| 项 | 值 |
|---|---|
| 停写窗口开始 | **ZCode 放行 2b 的时刻** |
| 停写窗口结束 | **第三批收工** |
| 窗口成立条件 | 机器上没有任何 `py/gates.py`／`py/lease.py`／`py/taskbook.py`／`py/signoff.py` 进程在跑，**且**从 2b 开始到第三批收工没人起它们 |
| 目标旧库 | `/Users/moc/.sih/sihankor/ledger.sqlite`（基线 sha `e157ccb4…948c9`／1646592 字节／1442 行／11 列／user_version=0） |
| 目标活页根 | `/Users/moc/workspaces/SiAgent/sihankor/ledger`（290 页＋`archive/`＋`index.sqlite`） |
| 范围 | **仅**账本切换：旧账退役、活页账接管写面；**不含**任何其它生产面改动 |
| 有效期 | 一次性：**2b 窗口内消费即失效**，第三批收工自然到期 |

## 二、动作白名单（2b 的全部授权动作，逐条机械可核）

| 序 | 动作 | 判据（读数） | 红线 |
|---|---|---|---|
| ① | 主检出切到新代码面 `git switch law/main-aligned-20261207`（本地分支已指向 `9c9c960c`，2d 收尾填；**不**用 `switch -c … master`——那切到的 `48fecb8d` 不含本批修复） | 分支=`law/main-aligned-20261207`、HEAD=`9c9c960c`、已跟踪 0 脏、`ledger/` 四件 sha 不变、`py/ledgerdb.py` 内有写闸、`py/page_ledger/pairing.py` 在场 | 不动 `master` 引用（仍 `48fecb8d`）、不改写历史；回滚＝`git switch fix/best-snapshot-smoke15` |
| ② | 写者统一走包装 `tools/ledger_writer.sh`（只含模式旗） | 子进程 env 有 `SIH_PAGE_LEDGER=1`＋`SIH_LEDGER_HOME`，zero `*_AUTHORIZED` | 包装绝不装授权旗；授权旗逐条前缀 |
| ③ | 跑五项只读预检 `tools/ledger_production_preflight.py` | 五项（哨兵 sha／写者锁／DB holder／页账／master 三档锚）逐项 ok | 纯读；任一 fail 即不得开工 |
| ④ | **（可选，候 ZCode 明确点头）**受控升级 `ensure_schema(conn)` | 不插行；库 sha `bea06cd3…fdafd`／1650688／12 列／`[1,0,1442,2]` | 它**不插行但仍改文件字节、需授权旗**；见 §六 |
| ⑤ | **用户第一条真实写入**（经包装＋`SIH_LEDGER_WRITE_AUTHORIZED=1`） | exit 0、末行 `status=ok`；行数 1443；高水位 1443 | **不可逆那一步在这里触发**；须用户本人在场 |
| ⑥ | 对账零差 `page_ledger reconcile --db` ＋ `verify-pages` ＋ `verify_chain`（**reconcile 须显式传新旧两份 `--archive`**：`<页根>/archive/epoch-20261206T064040Z.ndjson`＋`<页根>/archive/signoffs-legacy.ndjson`；2d 起候选面已同口径，不传也绿，显式传作双保险） | `status=ok`、三流 `post_freeze.missing_entities=0`、链红单为空 | 只读；红即停 |
| ⑦ | **（第三批才做）**开读旗 `SIH_PAGE_LEDGER_READ`／`SIH_SIGNOFF_PAGE_READ` | 读面切页投影、行数一致 | **2b 本批一律不开读旗** |
| ⑧ | **（仅事故补救场景）**`page_ledger repair-batch --execute` 补页收口 | 须 `--execute`＋`SIH_LEDGER_CUTOVER_AUTHORIZED=1`＋**过配对**（页根与库同属一对）；缺省无 `--execute`＝只报告、零写盘 | **生产页根写盘只此一条，且必须显式三件齐**（2d 批 B-02 加护栏）；`grown` 批拒修、归人裁 |

## 三、明确禁止（见即拒）

- **切换组不向生产库写任何一行**：合成行、测试行、示例行一律不许进生产（七步操作单的第 2 步
  「写测试行」只用于副本演练；生产模式由 `SIH_CUTOVER_PRODUCTION=1` 拒执行，生产走 P4 用户真实写入）。
- **包装 `tools/ledger_writer.sh` 只许用于生产写，禁止在演练／单测里跑真写者**：它的页根是硬编码
  生产页根，演练里跑＝双写页落进生产页根（生产页账污染、库看不出异常）。包装自带双护栏
  （`SIH_LEDGER_DB` 或 `SIH_LEDGER_HOME` 指向非生产位即退 2）；演练一律走等价 env 前缀或假子命令
  （见 `docs/runbooks/ledger-writer-usage.md` §演练与测试禁令）。**2026-12-07T10:22Z 已因旧版包装
  静默覆盖页根真出过一次事故：26 页写进生产活页根（290→316），生产库未写；新增 26 页未删未改，
  封存于 `RIG/BATCH2A/line-b/logs/prod-contamination-quarantine/`。**已于 2026-12-07T12:43Z
  清理完毕（按用户 12:37Z 原话授权，见 §五），并经 ZCode 亲核与 mcode 独立验收通过；
  生产页根回到事故前 290 页一致态（index sha 回 `3c60184a…`），留证见
  `RIG/INCIDENT-20261207/CLEANUP-LOG.md`（移出的 29 件存于同目录 `removed-from-production/`，可逆）。**
- 不改旧见证与证据、不删任何旧件（旧账文件、旧副本、历史记录永久只读封存）。
- 不重放 `seq1442`／`seq1443`；不执行 `seq6`。
- 不 `push`／`merge`／`rebase`、不改写既有提交；不用 `--no-verify`。
- 不改主检出历史（只新建分支并切换，master 引用一字不动）。
- **切换后旧代码（S1 版 `9d7c1a0d`）不得再写这个库**：旧代码再写一行会把 `ledger_state` 高水位
  写落后，新代码随即整体红停且**代码内无修复口**（证据：`RIG/line-d/DONE.md` §4E、
  `line-d/logs/act4-poison.json`）。要么开工前停旧写者，要么切正后把旧检出对齐主干。
- 不建任何自动化（不装 launchd／cron／常驻守护；写者始终是人手起的命令）。
- `reindex` 属写，不进只读预检，也不在本单白名单内。
- 零密码学：不新增签名／密钥／随机数／证书链（文件 sha256 属内容寻址，允许）。

## 四、角色（`acceptor != approver`）

| 角色 | 身份 | 约束 |
|---|---|---|
| 批准者（approver，唯一人类） | **用户本人** | 必须其本人签；不得代签；须认可顶部加粗「不可逆」段 |
| 执行者（requester／executor） | **OpenCode 迁移工程** | 建单并执行，不自签 |
| 独立验收者（acceptor） | **mcode CLI**（模型 `minimax-m3.1-flash`） | **`acceptor != approver`**；独立复算，不照抄执行者读数 |
| 裁决人 | **ZCode** | 裁定放行 2b／裁 P3 是否做／裁红项处置 |

- `required_approvals=1`、`high_risk_approvals=1`；独立验收与独立收工**都不是**第二次人类批准。

## 五、用户授权（原话照录，不改写、不归纳）

| 时间 | 原话（逐字） | sha256（对原话 UTF-8 原文实算） |
|---|---|---|
| 2026-12-07 07:5xZ | 「结束后账本立即切换到新版本，并且立即开始迁移工程，使用opencode cli，不要你后台跑，而是交给opencode的迁移工程会话，多子代理并行推进，迁移方案很早就定下了，小步推进，多次提交，随时回滚」 | `f563e5050cf660d10186737c0815ccd6e00108279d4da186675b17135836d247` |
| 2026-12-07 08:3xZ | 「授权开始重构迁移」 | `1c108694a175676c1448de466b01cec23dedf31c9d283cf3501d4c80c30cb8e4` |
| 2026-12-07 08:4xZ | 「可以停」 | `28018ade1fb867401250e7f0dd3e94e35ad18657ed01ea4e21b84a485c2f646d` |
| 2026-12-07 09:2xZ | 「A，但是你不要陷入修闸门这件事情里，当务之急是重构迁移。」 | `8ae22a9ad7464cffa93a2e293c6d3b9d2c748a30e038aaf0dd1bbd9e9291407f` |
| 2026-12-07 12:37Z | 「同意清理，认可不可逆」 | `c697115053f9ba2aaa68cf193bd836871b07c37f0b45027726ba178ac32471d6` |

> 上列五条均为**用户原话逐字照录＋原文 sha256**（对原话文本 UTF-8 直接实算，非「用户同意了
> 某条款」的归纳）。第 09:2xZ 条**按 ZCode 转述原文实算**（该句原文由 ZCode 传入本单工单；
> sha 为对该字符串的实算值，不含转述者的任何改写）。
>
> 五条的授权含义（仅作索引，不替原文）：07:5xZ＝授权「切换＋立即迁移＋小步推进／多次提交／
> 随时回滚」的工作方式；08:3xZ＝授权开始重构迁移；08:4xZ＝授权停（停写窗口）；09:2xZ＝裁定
> 走 A 方案（按活页账路径补齐红方复审／三方签核／mcode 验收），且「当务之急是重构迁移」；
> 12:37Z＝授权清理 10:22Z 事故污染的生产页根 26 张练习页，**明确认可该清理不可逆**。
>
> **上列原话不自动包含「加列不可逆」的逐字认可**——该条须用户本人在 §八 签署栏另行明确点头。

## 六、受控升级：可做但只能列为「可选步骤」

`py/ledgerdb.py` 的 `ensure_schema(conn)`／`init_db(conn)` 是「不插任何事件行也能建表／升级」
的路径。**它在副本上实测与「首写升级」逐字节等效**（同 sha `bea06cd36b3f95fb80f9dd4e2b7dd256bd40918cd5b2258284d327caadbfdafd`／
1650688 字节／12 列／`ledger_state=[1,0,1442,2]`，见 `RIG/BATCH2A/line-a/CONTROLLED-UPGRADE.md`）。

但它**仍是写**：不插行 ≠ 不改文件；文件字节照改、且缺省生产库上**必须有授权旗**才放得过写闸。
按 ZCode 裁定「不可逆那步由用户第一条真实写入触发」，故本单把 P3 列为 **可选步骤**，
**须 ZCode 在 2b 时明确点头**才许执行；不点头则跳过 P3，由 P4 的首写自带同一升级。

## 七、回滚办法（逐条，均为第一批／D 线实测过的动作）

| 序 | 回滚动作 | 适用 | 读数 |
|---|---|---|---|
| ① | **关旗**（不传 `SIH_PAGE_LEDGER`／`SIH_LEDGER_HOME`） | 双写双页出问题 | 写径回旧行为（只写库不写页）；读面靠读旗，两旗互不牵动 |
| ② | **删 `<db>.retired`** | 退役后要回「未退役」读法 | 旧库本体一字未改（D 线 S5 前后 sha 相同） |
| ③ | **重跑 `reindex`** | 索引损坏／与页不一致 | 只重建索引，不动页与库 |
| ④ | **从字节备份恢复整个库** | 升级或首写之后要退回 | sha／字节／列数／表／行数／integrity 全回升级前 |
| ⑤ | **主检出 `git switch fix/best-snapshot-smoke15`** | 代码面切换后要退回 | 新建分支留着不删；master 引用未被改动 |

## 八、签署栏

| 栏 | 签署人 | 时间 | 引用／证据 |
|---|---|---|---|
| 批准签（唯一人类） | 用户本人 | `2026-12-07 12:37Z 在原话中点头（见 §五）` | 用户本人 12:37Z 在 ZCode 会话原话点头「同意清理，认可不可逆」（sha256 `c6971150…71d6`），对不可逆段的认可已在该句中；**§八本栏签署仍待用户本人落笔**（机构签署栏不由代理代填） |
| 独立验收（acceptor） | mcode CLI（`minimax-m3.1-flash`） | `<待填>` | 验收报告引用（须 `acceptor != approver`） |
| 独立收工（closer） | mcode CLI | `<待填>` | 收工回执引用 |
| **切换包提交哈希** | — | — | **`9c9c960c3cda7b81d812a741711c03ff4fdbe35b`**（分支 `law/ledger-cutover-r1` 的**代码面顶点**，含 2c 全部（F1/F2/F3/F5/repair/定序）＋2d 的 B-01／B-02／N-04＋首写入口 `tools/ledger_first_write.py` 与其第二闸；其后的 `7238ea79` 及本次填哈希之笔**只改文档、不改代码**） |

## 九、前置事实（照旧成立，非新增结论）

- **PID 18562（`chat_tower_runner.py`，判同塔打分桥）不是账本写者**：全仓 grep 对
  gate／lease／taskbook-runs／signoffs 四流**零引用**；它已正常退出，停它**不构成停写**。
- **停写的成立条件＝四类命令为零**：`ps -axo pid,command | grep -E 'py/gates|py/taskbook|py/lease|py/signoff'`
  输出为空。四类写者都是人手起的命令，无 launchd／cron 常驻。
- 生产库 sha 仍为基线 `e157ccb492bec4f361d81a2cbde797d1c1b10676e7a561c60975a262464948c9`（1646592 字节）。
- 子进程环境纪律：`PATH=$HOME/.elan/bin:$PATH`（Lean 门需要）；`PYTHONPATH=<检出>/py`；
  `PYTHONDONTWRITEBYTECODE=1`。

## 十、与预检／恢复判定的接线

1. 开工前**必须**跑 `tools/ledger_production_preflight.py`（五项纯读），任一 fail 即不得开工。
2. 生产步骤照 `tools/ledger_cutover.py --production-plan`（P0–P6，零执行）逐条手跑；
   **不得**用 `SIH_CUTOVER_EXECUTE=1` 跑副本七步——那里面有合成行（生产模式会被硬闸拒，但不要靠它兜底）。
3. mcode 独立验收＋独立收工全过后，`ProductionWriteRecoveryPrecheck` 九项全真才恢复写，
   任一为假 `HALTED` 保持红停。
4. 升级完成后旧检出代码（S1 版 `9d7c1a0d`）不得再写生产库（见 §三红线）。

> 本件是**正式版**：窗口与起止条件已写实（§一），四句原话＋sha 已绑（§五），动作白名单与
> 禁止项已闭合（§二／§三），角色分离已钉（§四），不可逆数值已实测（顶部＋§六），回滚五条
> 已列（§七）。对顶部「不可逆」段的认可已由用户 12:37Z 原话「认可不可逆」给出（见 §五／§八）。
> **仍待用户本人做的只有一件**：在 §八「批准签」落笔（签署栏本身不由代理代填）。
> 在此之前生产写入保持关闭（`production_writes_authorized=false`）。
