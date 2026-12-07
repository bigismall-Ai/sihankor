# 账本切换授权单（草案·待人签）

- 日期：2026-12-07
- 状态：**草案（未签、未授权任何生产动作）**
- 权威口径：`CCR-ZCODE-DIRECTION-CORRECTION-002.md`（用户单人批准；`acceptor != approver`）＋
  `docs/production-write-recovery.md`（恢复写前五项预检）＋
  `experiments/rigs/redesign-2026-12-05/AUTHORIZATION-EVIDENCE.md` §八（恢复写条件）。
- 本件只落**授权单形状**，不执行任何生产动作；生产写入仍关闭。

> **首次恢复写入会给生产旧库就地加 `recovery_generation` 列，文件字节与基线会变——须用户本人在本单明确认可。**
>
> 具体地：`_ensure_schema_locked` 在首次真实写入时执行 `ALTER TABLE events ADD COLUMN
> recovery_generation INTEGER NOT NULL DEFAULT 0`。旧 1442 行数据不变，但 SQLite 文件头／页布局
> 随之改写，`ledger.sqlite` 的 sha256 必然离开基线
> `e157ccb492bec4f361d81a2cbde797d1c1b10676e7a561c60975a262464948c9`（升级前后 sha 差异由 D 线在副本上实测，
> 数值见 `RIG/line-d/DONE.md`）。这一步**不可逆**（旧库不再与基线逐字节相同），故须用户本人在本单
> 「用户授权」栏明确认可，不得由代理代认。

## 一、窗口与范围

| 项 | 值（草案，待用户填） |
|---|---|
| 停写窗口开始 | `<待用户填>` |
| 停写窗口结束 | `<待用户填>` |
| 目标旧库 | `/Users/moc/.sih/sihankor/ledger.sqlite`（基线 sha `e157ccb4…948c9`，1442 行，11 列，user_version=0） |
| 目标活页根 | `/Users/moc/workspaces/SiAgent/sihankor/ledger`（290 页＋`archive/`＋`index.sqlite`） |
| 范围 | 账本切换：旧账退役、活页账接管读面；**不含**任何其它生产面改动 |
| 有效期 | `<待用户填>`（一次性，消费即失效） |

## 二、动作白名单（本单只授权下列动作，逐条机械可核）

| 序 | 动作 | 判据（读数） | 红线 |
|---|---|---|---|
| 1 | 开双写旗 `SIH_PAGE_LEDGER=1`＋`SIH_LEDGER_HOME=<活页根>` | 旗真生效（`write_enabled=true`） | 不传旗即复原 |
| 2 | 写一条测试门禁行（`append_ledger_row`） | 末行 JSON `status=ok`、行带 `ts` | 只追加不可删；该行永久留账 |
| 3 | 页生成（`page_ledger verify-pages`） | `pages=原+1`、`problems=[]` | 页只追加不可删 |
| 4 | 对账零差（`page_ledger reconcile --db`） | `status=ok`、三流 `post_freeze.missing_entities=0` | 只读，红即停 |
| 5 | 旧库退役（`page_ledger retire-old`，须 `SIH_LEDGER_CUTOVER_AUTHORIZED=1`） | `retired=true`、`<db>.retired` 在盘 | 删标记即回滚（旧库本体不动） |
| 6 | 读投影行数对表 | 三流投影 == 旧库行数（逐流比） | 只读，红即停 |
| 7 | 关旗复原（`SIH_PAGE_LEDGER_READ` 关） | 读面回旧路、行数一致 | 复原动作本身 |

工具入口：`tools/ledger_cutover.py`（`--plan` 零执行；`SIH_CUTOVER_EXECUTE=1` 才真跑，每步四件：
前置断言／命令原文／读数断言／回滚动作）。预检入口：`tools/ledger_production_preflight.py`
（五项纯读：哨兵／写者锁／DB holder／页账／master；任一 fail 即拒绝开工）。
恢复写入判定：`py/governance_integration/recovery_policy.py`
（九项布尔全真才 `RESTORE_PRODUCTION_WRITES`，否则 `HALTED`）。

## 三、禁止动作（本单一律不授权，见即拒）

- 生产复原、重放 `seq1442`／`seq1443`、改旧见证、执行 `seq6`（`docs/production-write-recovery.md` §4）。
- 删除／重建任何旧证据、旧副本、历史记录（永久只读封存）。
- `push`／`merge`／`rebase`／改写既有提交；`--no-verify`。
- 打开／读取／列出 `/Users/moc/.sih/` 以外任何非本单范围目标；`reindex` 打到生产（属写，
  不进只读预检）。
- 第二个人类批准要求（`SECOND_HUMAN_APPROVAL_REQUIRED=False`）——独立验收不是第二次批准。
- **升级完成后不得再用旧检出代码（S1 版 `9d7c1a0d`）写生产库**：旧代码再写一行会把
  `ledger_state` 高水位写落后，新代码随即整体红停且**代码内无修复口**。要么开工前先停旧写者，
  要么切正后把旧检出对齐主干。证据指针：`RIG/line-d/DONE.md` §4E、`line-d/logs/act4-poison.json`。

## 四、人员分离（机械可核）

| 角色 | 身份 | 约束 |
|---|---|---|
| requester（建单并执行） | OpenCode | 建单、执行，不自签 |
| approver（唯一人类批准） | 用户本人 | **必须其本人签**；不得代签 |
| acceptor（独立验收） | mcode CLI（`minimax-m3.1-flash`） | **`acceptor != approver`** |
| closer（独立收工） | mcode CLI | 收工人独立（非建单／执行者） |

- `required_approvals=1`、`high_risk_approvals=1`；`acceptor != approver` 保留。
- 独立验收与独立收工**都不是**第二次人类批准；也不构成额外红停。

## 五、用户授权（原话照录，不改写、不归纳）

| 时间 | 原话 | sha256 |
|---|---|---|
| 2026-12-07 07:5xZ | 「结束后账本立即切换到新版本，并且立即开始迁移工程，使用opencode cli，不要你后台跑，而是交给opencode的迁移工程会话，多子代理并行推进，迁移方案很早就定下了，小步推进，多次提交，随时回滚」 | `f563e5050cf660d10186737c0815ccd6e00108279d4da186675b17135836d247` |
| 2026-12-07 08:3xZ | 「授权开始重构迁移」 | `1c108694a175676c1448de466b01cec23dedf31c9d283cf3501d4c80c30cb8e4` |
| 2026-12-07 08:4xZ | 「可以停」 | `28018ade1fb867401250e7f0dd3e94e35ad18657ed01ea4e21b84a485c2f646d` |

> **上列三条是用户原话逐字照录＋原文 sha256（对原话 UTF-8 原文实算），不是「用户同意了某条款」的
> 归纳。** 第 07:5xZ 条授权「切换＋立即迁移＋小步推进／多次提交／随时回滚」的工作方式；第 08:3xZ 条
> 授权开始重构迁移；第 08:4xZ 条授权停（停写窗口）。
>
> **本单签署前，用户须在「批准签」栏对「首次恢复写入给旧库就地加 `recovery_generation` 列、字节与
> 基线改变且不可逆」这一条明确认可**（见本件顶部加粗段）。上列原话不自动包含该认可的逐字条款；
> 该条须用户本人在签署时另行明确点头。

## 六、前置动作已做（事实记录，非新增结论）

- **2026-12-07T08:46Z**：PID 18562（`chat_tower_runner.py`，判同塔打分桥）已正常退出；
  **它不写四流账本**（全仓 grep 对 gate／lease／taskbook-runs／signoffs 四流零引用），
  停它不构成「停写」。
- 账本四流的写者是人为起的命令，不是常驻进程——`py/gates.py`／`py/taskbook.py dispatch|collect`／
  `py/lease.py`／`py/signoff.py sign`；`sih` 运行时（`runtime/sihruntime`）不调它们，也没有
  launchd／cron 常驻写四流。**本单开工前须由执行者现场核这四类进程为零**，并把命令与输出贴进
  证据目录：
  `ps -axo pid,command | grep -E 'py/gates|py/taskbook|py/lease|py/signoff'`。
- 生产库 sha 仍为基线 `e157ccb492bec4f361d81a2cbde797d1c1b10676e7a561c60975a262464948c9`
  （这条事实照旧成立）。

## 七、签署栏（待填）

| 栏 | 签署人 | 时间 | 引用／证据 |
|---|---|---|---|
| 批准签（唯一人类） | 用户本人 | `<待填>` | 原话三句＋sha（见 §五）＋对「加列不可逆」的明确认可 |
| 独立验收（acceptor） | mcode CLI | `<待填>` | 验收报告引用（须 `acceptor != approver`） |
| 独立收工（closer） | mcode CLI | `<待填>` | 收工回执引用 |

## 八、与预检／恢复判定的接线

签署并进入窗口后，开工前**必须**：

1. 跑 `tools/ledger_production_preflight.py`（五项纯读）——任一 fail 即不得开工。
2. 按 `tools/ledger_cutover.py --plan` 复核七步计划，再 `SIH_CUTOVER_EXECUTE=1` 执行。
3. mcode 独立验收＋独立收工全过后，`ProductionWriteRecoveryPrecheck` 九项全真才恢复写，
   任一为假 `HALTED` 保持红停。
4. 升级完成后旧检出代码（S1 版 `9d7c1a0d`）不得再写生产库（见 §三红线；证据指针
   `RIG/line-d/DONE.md` §4E、`line-d/logs/act4-poison.json`）——开工前停旧写者，或切正后
   把旧检出对齐主干。

> 本件是**草案**：窗口、有效期、签署栏与「加列不可逆」的明确认可均待用户本人落笔。
> 在用户签署前，生产写入保持关闭（`production_writes_authorized=false`）。
