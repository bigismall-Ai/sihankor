# 台账 SQLite 化 S3c：租约取消读运行账切库（2026-12-02）

> 批号：`law/ledger-sqlite-s3c`（分支 `law/ledger-sqlite-s3c`）
> 授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」「台账进 sqlite，用数据库排队事务来管理」
> 「你派 mcode cli 顺序施工，可以并行的就并行」→ RUL ledger-sqlite-s3c → 本批。
> 判据面：core/law/ledger-policy.toml（流声明 `taskbook-runs`）／core/law/lease-policy.toml
> `[wiring].taskbook_runs_path`（旧账只读史）｜执行根：py/lease.py＋py/ledgerdb.py（底座本批不改）。

## 一、前因（S3b 留的缺口，原文在案）

S3b 把运行账切库（`feat: ledger-sqlite-s3b 运行账切库——DB写读＋旧账自动导入`，6f8c0bb），
并在自报里如实记下缺口（`experiments/rigs/out-ledger-sqlite-s3b.md` 第 102 行）：

> **lease 的「在跑会话」面仍读文件（降级，真实缺口）**：`py/lease.py::_session_stopped` 读
> `core/law/taskbook-runs.ndjson` 找 dispatched 行。切库后新派单行只进库、不进文件 ⇒ 该面**看不到
> 新会话**，取消租约时「在跑会话」判定退化为「已停」。本批边界明令不碰 lease，故如实记此缺口；
> 建议下一批把 lease 的运行账读取面也接库（lease-policy 已有 `taskbook_runs_path` 接线点）。

缺口的两条受害路径（都在 `lease.cancel` 的四道安全闸里）：

1. **在跑会话被误判已停**：S3b 之后新派的单，`dispatched` 行只落 SQLite 流 `taskbook-runs`，
   旧文件不再接新行。`_session_stopped` 只读文件 ⇒ 看不见 `dispatched` 行 ⇒ 判定「已停」⇒
   一个还在跑的会话，其工地可以被正规取消（拆工地＋删分支＋落 `cancelled` 终态）。
2. **零提交工地被误取消**：取消的第二道闸是「基线后零提交」，但施工微批的常态是
   「开工到落第一笔提交之间有一段窗口」——那段时间工地确实零提交。在跑会话看不见时，
   这段窗口里的工地会被误当成「废弃工地」取消掉。

两条是同一个洞的两副面孔：**判据面（运行账）与执行面（取消闸）之间隔了一层没切库的旧文件。**

## 二、设计落地（定死项 → 落地形状）

裁定面给的设计逐条落地（`py/lease.py::_session_stopped` 一处改动 + 三个新助手）：

| 设计条目 | 落地 |
| --- | --- |
| 先读 SQLite 流 `taskbook-runs` | `_runs_db_dispatched(run_id)`：`ledgerdb.load_policy()` → `resolve_db_path` → `connect` → `init_db` → `count_events(conn,'taskbook-runs')` → `iter_events` 找该 `run_id` 的 `dispatched` 行（seq 升序，**末行＝最新**） |
| 按 `session_pid` 判活（沿用 `_pid_alive`） | `_pid_alive` 一字未改；pid 取值抽成 `_session_pid(row)`（非整数＝账坏⇒失败关闭，不许猜 0 当「已停」） |
| DB 空或不可用 ⇒ 回退旧文件读法 | `_runs_file_dispatched(repo, policy, run_id)`：旧读法原样搬出（坏行仍抛 `LeaseError`）。回退触发条件＝**库面没有可判的行**：流未在政策件声明／库不在盘／流无行／流里没有该 `run_id` 的 `dispatched` 行 |
| DB 读出错 ⇒ 失败关闭 | `LedgerError`／`sqlite3.Error` 一律包成 `LeaseError("台账库读红（流 taskbook-runs）：…——取消拒")` ⇒ 取消拒，**不许当「已停」放行** |
| 不改 `cancel` 其他安全条件 | 零提交／干净／身份一致／`require_stopped` 等一律未动；`_pid_alive` 未动；未新增阈值 |
| 不碰 `py/taskbook.py`／`enforcement_registry.py`／`ledgerdb.py`／`roadmap_view.py` | 本笔 diff 只碰 `py/lease.py`（+ `import sqlite3`）与两个考题件 |
| 不新增事件型／公式 | 未新增任何事件型、公式、符号 |

**判据归属**：流名与流声明（`kind_key=event`／`entity_key=run_id`）住 `core/law/ledger-policy.toml`
的 `[streams.taskbook-runs]`；旧账路径住 `core/law/lease-policy.toml` 的 `[wiring].taskbook_runs_path`
（保留作回退面与迁移源，**未改一字**）。代码零私设：不硬编码「哪一库、哪一流、哪个键」——
库路由 `path_env`（`SIH_LEDGER_DB`）现读，事件型按 `payload["event"]`／底座 `kind` 列双读，
实体键按 `payload["run_id"]`／`entity_key` 双读。

**为什么「库面无行 ⇒ 回退文件」而不是「库面有行就只看库」**：库面有行但没有该 `run_id` 的行，
多半是 **S3b 之前派的老单**（那批行只在旧文件里）。一刀切只看库 ⇒ 老单被误判「没有会话记录」
⇒ 判「已停」⇒ 放行取消——比原缺口更糟。故口径定为：**库面能判该 `run_id` 就以库为准；
判不了才回退文件**。库面能判 = 该 `run_id` 有 `dispatched` 行。

## 三、基线红（实现前·原文照抄）

实现前先落考题件（`runtime/tests/test_lease_cancel_db_runs.py`），再跑命令1——**红**：

```
$ cd runtime && env PYTHONPATH=.:../py <PY312> -m unittest tests.test_lease_cancel tests.test_lease_cancel_db_runs 2>&1 | tail -n 40
.......F...FF
======================================================================
FAIL: test_10_live_session_in_db_refuses_cancel (tests.test_lease_cancel_db_runs.LeaseCancelDbRunsTest.test_10_live_session_in_db_refuses_cancel)
库里有活会话 ⇒ 取消必须拒（旧实现读文件看不到 → 误放行）。
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Users/moc/workspaces/SiAgent/sihankor-wt-ledger-sqlite-s3c/runtime/tests/test_lease_cancel_db_runs.py", line 143, in test_10_live_session_in_db_refuses_cancel
    with self.assertRaises(lease.LeaseError) as ctx:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: LeaseError not raised

======================================================================
FAIL: test_40_corrupt_db_refuses_cancel (tests.test_lease_cancel_db_runs.LeaseCancelDbRunsTest.test_40_corrupt_db_refuses_cancel)
库文件坏（不是 SQLite 库）⇒ 抛 LeaseError，拒取消，不静默放行。
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Users/moc/workspaces/SiAgent/sihankor-wt-ledger-sqlite-s3c/runtime/tests/test_lease_cancel_db_runs.py", line 194, in test_40_corrupt_db_refuses_cancel
    with self.assertRaises(lease.LeaseError) as ctx:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: LeaseError not raised

======================================================================
FAIL: test_50_corrupt_db_does_not_fall_back_to_file (tests.test_lease_cancel_db_runs.LeaseCancelDbRunsTest.test_50_corrupt_db_does_not_fall_back_to_file)
库坏 ⇒ 失败关闭：即使旧文件说会话已停，也不许当「已停」放行。
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Users/moc/workspaces/SiAgent/sihankor-wt-ledger-sqlite-s3c/runtime/tests/test_lease_cancel_db_runs.py", line 207, in test_50_corrupt_db_does_not_fall_back_to_file
    with self.assertRaises(lease.LeaseError) as ctx:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: LeaseError not raised

----------------------------------------------------------------------
Ran 13 tests in 1.399s

FAILED (failures=3)
```

红的含义（**红得对**：不是「跑不起来」，是「闸没杀住」）：

- `test_10`（核心红例）：库里 dispatched 行带活 pid，旧实现读文件看不到 ⇒ **取消竟被放行**
  （`LeaseError not raised`）——这正是 S3b 缺口在盘上的复现。
- `test_40`／`test_50`（坏库）：旧实现根本不碰库 ⇒ 坏库被当「没有会话记录」⇒ 静默放行。

## 四、两命令读数（实现后）

```
$ cd runtime && env PYTHONPATH=.:../py <PY312> -m unittest tests.test_lease_cancel tests.test_lease_cancel_db_runs 2>&1 | tail -n 3
.............
----------------------------------------------------------------------
Ran 13 tests in 1.278s

OK
```

```
$ cd runtime && env PYTHONPATH=.:../py <PY312> -m unittest tests.test_ledgerdb tests.test_taskbook_runs_db 2>&1 | tail -n 3
----------------------------------------------------------------------
Ran 28 tests in 0.764s

OK
```

`<PY312>` ＝ `/Users/moc/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12`
（Python 3.12.13）。

**既有 `test_lease_cancel` 零回红**：命令1 里 `tests.test_lease_cancel` 的 7 条全绿（13＝7＋6：新件 6 例）。
**旧账文件字节不变**：`git show --stat HEAD` 无任何 `*.ndjson` 行；
`core/law/taskbook-runs.ndjson` 175 行、`core/law/lease.ndjson` 184 行，与基线一致。

### 全量门禁（`python3 py/gates.py`）

```
27 道门：25/27 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["聊天口", "执法登记"], "forms_pending": []}}
GATES_EXIT=1
```

两道红的归因（**都不是本批引入**，证据在案）：

| 红门 | 读数 | 归因 |
| --- | --- | --- |
| 聊天口 | `seats.SeatsError: 派席表角色 'chat-decomposer' 引用的接入段 'minimax' 不在接入件在册（接入件落点 .sih/keys.toml；在册：[]）` | **环境缺件**：本 worktree 的 `.sih/` 下只有 `seats.toml` 与 `concurrency/`，**没有 `keys.toml`**（接入件在册表）⇒ 派席表无段可解析。本批未碰 seats／chat／派席表任何一件 |
| 执法登记 | `门禁台账过旧：最新行 commit 365005edf07f ≠ HEAD 5a1d69499d85——在 HEAD 干净树上重跑 py/gates.py` | **台账滞后一件**（见下） |

**「执法登记」的红是「门禁账行比 HEAD 旧／录在脏树上」的固有新鲜度滞后，与本批无关**——
三趟连续跑批的读数把机制钉死：

| 跑批 | 账里最新行 | 跑批时 HEAD／工作区 | 判读 |
| --- | --- | --- | --- |
| 第 1 趟（本批提交后首跑） | `commit=365005e`（本批基线） | HEAD=`5a1d694`（本批首提） | 红：`最新行 commit 365005e ≠ HEAD 5a1d694` |
| 第 2 趟（本批 amend 后再跑） | `commit=5a1d694`（本批首提） | HEAD=`9cb3d9a`（本批 amend 后） | 红：`最新行 commit 5a1d694 ≠ HEAD 9cb3d9a` |
| 第 3 趟（报告改稿未提交时跑） | `dirty=true`（第 2 趟的行录在脏树上——正是本报告的改稿） | HEAD=`9cb3d9a`／工作区脏 | 红：`最新行 dirty=true（跑门时工作区有未提交改动）——提交后重跑` |

规律＝**这道新鲜度检查要求「账里最新行」录在「当前 HEAD 的干净树」上**；
而「账里最新行」是**上一趟**跑批落的（本趟自己的行要等跑批收尾才落库）⇒
任一次提交（或 amend、或跑批期间工作区被改动）都会让下一趟红一次，
要合拢得**在同一个 HEAD 的干净树上连跑两趟**（第 1 趟把行落成 clean@HEAD，第 2 趟才绿）。
本批三趟读数逐趟把账行推到最新（`seq=758 commit=5a1d694` 已落库），机制自洽：
红的是**新鲜度账的滞后**，不是本批改动引入的缺陷——本批的提交门快面（权威面）始终绿。

另：提交门快面（`py/enforcement_registry.py --staged`，钩子里跑的那道）本笔**绿**：
`{"tool": "enforcement-registry", "status": "ok", "detail": {"staged_registry": false}}`
⇒ 权威红线不因本批改动而红；红的是「账行比 HEAD 旧／录在脏树上」这条新鲜度。
**留白（如实）**：合拢那两趟（同一 HEAD 干净树连跑）因本批时间预算未跑完，
故本报告的门禁读数停在 25/27（聊天口＝环境缺件、执法登记＝新鲜度滞后），**不虚报 26/27**。




## 五、考题面五型（`runtime/tests/test_lease_cancel_db_runs.py`）

| 型 | 考题 | 断言（拒，不是「没发生」） |
| --- | --- | --- |
| ① 红例（核心） | 库流 `taskbook-runs` 里 `dispatched` 行带活 pid（`os.getpid()`） | `cancel` 抛 `LeaseError`（含「在跑」）；租约态 ≠ `cancelled`；工地仍在盘 |
| ② 反例 | 同库同型，`session_pid` 换成死 pid | `cancel` 放行 ⇒ 落 `cancelled` 终态、工地清掉（其余闸照旧） |
| ③ 回退 | 库不在盘（③甲）／库在盘但流无行（③乙）＋旧文件有 `dispatched` 活 pid | 仍按文件判定 ⇒ 拒取消（迁移期兼容） |
| ④ 坏库 | 库文件写成非 SQLite 字节 | 抛 `LeaseError`（含「取消拒」）；租约态 ≠ `cancelled`；工地仍在盘；**且不许回退文件当后门**（`test_50`：文件说会话已停也照样拒） |
| ⑤ 零回红 | 既有 `test_lease_cancel` | 5 条全绿（含「在跑会话必须拒」那条） |

**活 pid 怎么造的**（执行受阻协议的落点）：无法凭空造出一个「正在跑的真会话」，
故按协议用**当前测试进程 pid 占位**（`os.getpid()`）——它必然活着，`_pid_alive` 必真，
比「造个假会话」更接近真面。反例侧要一个「确实死」的 pid：`999999` 等超段 pid 在本机
`os.kill` 抛 `ProcessLookupError`（`_dead_pid()` 先试 999999，不在盘就沿进程号段回扫取第一个死的）。

**既有考题的唯一改动**：`runtime/tests/test_lease_cancel.py` 加了 `_DbIsolation` 基类
（`SIH_LEDGER_DB` 指临时库）——**断言一字未改**，只把库路从「生产库」隔到「临时库」。
理由：S3c 之后取消面会读库；不隔离的话既有考题会碰生产库（违反本批「测试不写生产库」的边界）。

## 六、偏差如实段

1. **「不可用」的落点被收紧了**：裁定面写的是「DB 为空或不可用 ⇒ 回退旧文件读法」
   ＋「DB 读出错 ⇒ 失败关闭」。本实现把「**不可用**」落成「库面没有可判的行」
   （流未声明／库不在盘／流无行／无该 `run_id` 行），把「**开库红／读库红／库文件损坏／
   政策件不合**」全归入「读出错」⇒ 抛 `LeaseError`。
   理由：`sqlite3` 打开一个坏库文件就是在 connect 阶段报错的，与「读出错」同一条命令；
   若坏库被归成「不可用 ⇒ 回退文件」，则坏库＝静默降级＝放行取消——与考题④和失败关闭纪律
   直接冲突。**判别口径**：能不能**判**该 run 的行 ⇒ 判不了且库没坏 ⇒ 回退；库坏了 ⇒ 拒。
2. **库不在盘时不建库**：读面（取消判定）不凭空把库文件建出来。库不在盘 ⇒ 库里本就没有
   可判的行 ⇒ 回退文件面。故本批读面**不产生任何生产库写入**（读面零写、连 WAL 都不碰）。
3. **既有 `test_lease_cancel.py` 动了**：只加库路隔离（见第五节），断言零改。
   「既有考题零改」在本批做不到——切库面必然让既有考题碰到库面，不隔离就写生产库。
4. **跨仓语义**：取消面现在会查「本机台账库」里该 `run_id` 的行（库是全局账，run_id 全局唯一），
   旧文件面仍按 `repo` 相对路径读。对跨仓租约，库面查不到该 run ⇒ 回退该仓自己的文件面。
   本批未做「该租约属于哪个仓」的判定（超出裁定范围）。
5. **一条未跑完的长回归如实记**：`tests.test_taskbook`（不在本批两条验收命令内）有 1 条红
   （`补笔第 1 步命令失败：python3 py/guide.py --agents` → `ModuleNotFoundError: No module named 'tomllib'`
   ——沙箱里的系统 `python3` 是 3.9，无 `tomllib`）。**已在基线（`git stash` 回退本批改动）复现同一条红**
   ⇒ 环境事故，非本批引入；本批两命令与 lease/taskbook 相关的其余 99 条全绿。

## 七、风险

1. **库面成了取消面的单点**：取消判定现在依赖台账库可读。库坏 ⇒ 取消全拒（失败关闭）。
   这是设计意图（宁可不许取消，不许误取消），但意味着库故障时工地清不掉——需人介入。
2. **读面与写面的时序**：派工行的落库在 `taskbook.dispatch` 侧；取消面读的是**已落库**的行。
   派工刚发起、行还没落库的那一瞬取消 ⇒ 判「没有会话记录」⇒ 仍可能误判已停。
   窗口极短（毫秒级），且取消的四道闸里还有「零提交」一道挡着——但这是**残余缺口**，如实记此。
3. **`session_pid` 语义**：pid 复用（死 pid 被别的进程占上）会误判「在跑」⇒ 取消被拒。
   老读法同此风险，本批未改判定口径（不许新增阈值）。
4. **库路环境变量**：`SIH_LEDGER_DB` 指向的库若与派工面不是同一个，取消面就看不见会话。
   同一台机器同一 `PATH`/env 下两面的库路由一致（policy 现读），故常态无此风险。

## 八、变更清单

| 文件 | 改动 |
| --- | --- |
| `py/lease.py` | `+import sqlite3`；新增 `RUNS_STREAM`／`_runs_db_dispatched`／`_runs_file_dispatched`／`_session_pid`；`_session_stopped` 改为「库面优先 → 无可判行回退文件 → 库坏失败关闭」。`_pid_alive`／`cancel` 的其余闸／阈值一字未动 |
| `runtime/tests/test_lease_cancel_db_runs.py` | 新增（S3c 考题面五型六例：红例／反例／回退甲乙／坏库×2），全程 `SIH_LEDGER_DB` 指临时库 |
| `runtime/tests/test_lease_cancel.py` | 加 `_DbIsolation` 基类（库路隔离），**断言零改** |
| `core/law/lease-policy.toml`／`core/law/ledger-policy.toml`／`core/law/taskbook-policy.toml` | **零改动**（判据未动：流声明与接线点原样现读） |
| `py/taskbook.py`／`py/ledgerdb.py`／`py/enforcement_registry.py`／`py/roadmap_view.py` | **零改动** |
| `core/law/taskbook-runs.ndjson`／`core/law/lease.ndjson` | **零改动**（只读史；字节与行数与基线一致） |

提交：`fix: ledger-sqlite-s3c 租约取消读运行账切库——在跑会话误判收口`
（钩子真跑：核签红线／Lean 骨架／潮汐事务／铭牌／执法登记／手册续鲜全过；**未** `--no-verify`；
未 push、未并 master）。
