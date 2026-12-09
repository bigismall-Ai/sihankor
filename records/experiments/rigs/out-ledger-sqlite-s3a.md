# 完工报告：台账 SQLite 化 S3a——租约账切库（lease 流）

- 分支：`law/ledger-sqlite-s3a`｜基线：`53c87e6`（＝master，批 S3a 开工 HEAD；S1 已并入 `64b3a9d`）
- 提交：`458d7d4`（`feat: ledger-sqlite-s3a 租约账切库——DB写读＋旧账自动导入`；钩子真跑，未 `--no-verify`；未并 master、未 push）
- 解释器：`/Users/moc/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12`
- 库路：验收命令一律 `SIH_LEDGER_DB` 指临时库（测试内部自指 tmp 库）——生产库未写

## 一、前因

用户裁定原话（2026-12-02）：「台账需要优化，并行推进是常态」「台账进 sqlite，用数据库排队事务来管理」。

并行派单撞文件：租约账 `core/law/lease.ndjson` 是单文件 append-only＋哈希链账——每笔写都要
读旧账、算 `prev`/`hash`、追加（读-改-写语义）。多个工地并行派单时同文件既是读面又是写面，
并行推进＝互撞文件，且撞坏了谁都查不出是谁写的。

S1（已并 master）交付了底座：`py/ledgerdb.py`（事务只追加＋sha256 链＋旧账导入对表）＋
`core/law/ledger-policy.toml`（库路／链参数／流声明四流）。S1 明确**不切任何读者**。
本批 S3a 是第一个切读者的微批：把租约账的读写切到 SQLite 流 `lease`，旧文件退化为只读史。

## 二、设计落地（照批次书定死，未另起）

`py/lease.py`（唯一实现改动面，142＋／8−）：

1. **默认账读写切 DB**：默认账（本仓内 canonical 账路 `core/law/lease.ndjson`）的读面
   `load_ledger` 与写面 `append_event` 改走底座流 `lease`；旧 `lease.ndjson` 只读（导入源＋历史）。
2. **首次自动导入（幂等）**：流空且旧账在盘 ⇒ 自动 `import_legacy`（同 legacy 行号 dedup，
   重复读不重复落）；导入后 `verify_chain('lease')` 绿。
3. **显式临时路径保留文件读法**：仓外显式路径（如沙箱仓的账件）仍按文件读/写——既有考题
   （`test_lease.py`／`test_lease_cancel.py`／`test_taskbook_merge_gate.py`）**零改**。
4. **字段闭集校验留在本件原处，未放宽**：DB 面读出的行补齐 `prev`/`hash` 后与文件行同形
   （12 键），越闭集的多键/缺键/越事件型照样红；写面越闭集仍 `LeaseError` 拒。
5. **链口径分工**：DB 面链验走底座口径（`ledgerdb.verify_chain`，sha256／链头 `GENESIS-LEDGER`）；
   文件面仍走本件口径（sha16／链头 `0000000000000000`）。
6. **四个读面改 DB 聚合**：`status`／`renew`／`cancel`／`sweep` 的现势一律经同一个
   `load_ledger` 推导（不设内存态的口径不变）；写面一律经同一个 `append_event`。

未碰（批次书边界）：`py/ledgerdb.py`、`py/taskbook.py`、`py/enforcement_registry.py`、
`py/roadmap_view.py`；不新增事件型；不改数学模型；旧账文件一字未改。

## 三、迁移读数（临时库，2026-12-02）

| 读数 | 值 |
|---|---|
| 旧账文件行数（导入源） | 180 |
| 导入后底座流 `lease` 行数 | 180（`origin=legacy`，`legacy_line=1..180`） |
| `ledgerdb.py verify --stream lease` | `{"events":180,"ok":true,"problems":[],"stream":"lease"}` |
| 推导现势 | 62 张租约 |
| 旧账文件字节 | **未改**（`git diff --stat core/law/lease.ndjson` 空） |

## 四、三条验收（读数照抄）

**基线红原文（实现前·命令1）**——由 `git stash` 换回实现前状态真跑，非事后追述：

```
ERROR: test_lease_ledger_db (unittest.loader._FailedTest.test_lease_ledger_db)
----------------------------------------------------------------------
ImportError: Failed to import test module: test_lease_ledger_db
ModuleNotFoundError: No module named 'tests.test_lease_ledger_db'
Ran 24 tests in 5.162s
FAILED (errors=1)
```

**命令1**：`cd runtime && env PYTHONPATH=.:../py <PY312> -m unittest tests.test_lease tests.test_lease_cancel tests.test_lease_ledger_db 2>&1 | tail -n 3`

```
Ran 35 tests in 5.644s

OK
```

**命令2**：`cd runtime && env PYTHONPATH=.:../py <PY312> -m unittest tests.test_ledgerdb tests.test_taskbook_merge_gate 2>&1 | tail -n 3`

```
Ran 24 tests in 0.694s

OK
```

**命令3**：`env SIH_LEDGER_DB=<临时库> PYTHONPATH=py <PY312> py/lease.py status`

```
  租约 62 张｜账 180 行｜账路 /Users/moc/workspaces/SiAgent/sihankor-wt-ledger-sqlite-s3a/core/law/lease.ndjson
  台账流 lease｜库 /var/folders/.../tmp.hpO74dCLXW/ledger.sqlite｜旧账 /Users/moc/workspaces/SiAgent/sihankor-wt-ledger-sqlite-s3a/core/law/lease.ndjson（只读史）
  租约               态           漂移  分支                       持有者
  ls-43441a05c4e965d1 returned     0  law/anchors              unknown
  ...
  ls-6b2c9f1837309d31 sealed       8  law/p5d1-book-models     d
末行：{"tool": "lease", "status": "ok", "detail": {"leases": [...], ...}}
```

**新增考题**：`runtime/tests/test_lease_ledger_db.py`（12 题，五型）——写路径（旧账字节不变／
落库）／读路径（DB 读＋状态折叠）／迁移（自动导入幂等＋链绿＋再读不重复）／显式临时路径
（仍按文件读写、零改既有考题）／负例五型（坏行、多键缺键、越事件闭集在文件面与 DB 面都红，
绕过写面闸手写进库的坏行读面照样抓住）。新件自身：12 题全绿。

## 五、偏差如实段

1. **切库判据＝「账路在本仓 ROOT 内」**，不是「账路等于政策件默认路径」。原因：`load_ledger(path, policy)`
   与 `append_event(draft, path, policy)` 没有 repo 参数，无法问「这是不是本仓的默认账」；
   用「在本仓 ROOT 内」判定，既让本仓（含任一 worktree）的默认账走 DB，又让沙箱仓（临时目录里的
   真仓）的账件留在文件面——既有考题零改。代价：主检出（权威仓）的账件在本 worktree 上下文里
   不在 ROOT 内 ⇒ 仍按文件读（见 §六 风险 1）。
2. **DB 面链口径换成了底座口径**（sha256／链头 `GENESIS-LEDGER`），文件面链口径（sha16／
   链头 `0000000000000000`）不再在 DB 面适用。旧账行自带的 `prev`/`hash`（文件链口径）作为
   payload 数据原样留在库里当史，新行的 `prev`/`hash` 取底座链列——读面 `setdefault` 补齐成同形
   12 键，字段闭集校验一字未松。**这不是字段闭集的放宽，是链口径的换面**（法条面 AX-APPEND 的
   链承诺由底座承接）。
3. **`core/law/cli-registry.toml` 里租约的说明仍写「租约账 core/law/lease.ndjson 只追加＋哈希链」**——
   本批未改法源侧文字（改判据走裁定，不走改码）。实况：该文件已退化为只读史，活账是 SQLite 流 `lease`。
   列为后续项（须随裁定改）。
4. **验收命令没带 `SIH_LEDGER_DB`**：隔离由新考题件内部 `mock.patch.dict` 自指 tmp 库完成
   （生产库路径 `~/.sih/sihankor/ledger.sqlite` 全程未写）。命令3 显式给了临时库路径。
5. **基线红用 `git stash` 换回实现前状态实跑**（不是事后追述），跑完 `stash pop` 复原。

## 六、风险

1. **补合并绊线（`test_taskbook_merge_gate.py`）仍读文件**：该件读「权威仓」的
   `core/law/lease.ndjson`。在本 worktree 上下文里权威仓不在 ROOT 内 ⇒ 仍按文件读，
   **看不见 DB 里新写的租约**（绊线在本 worktree 语境下对新建约失牙）；在主检出上下文里
   ROOT＝主检出 ⇒ 改读 DB，绊线恢复牙齿，且可能**新暴露**「分支已合并但租约未归还」的旧活
   （语义更对，但可能由绿转红）。本批未在主检出语境实跑该件（不在本批边界内）。
2. **其他直读该文件的面未切**：`py/evolution.py` 的观察源清单、`core/law/taskbook-policy.toml`
   的 `collect.ledger_paths`（台账行认定面）仍指 `core/law/lease.ndjson`——该文件冻结后，
   这些面看到的是历史快照。按批次书边界，这些属 S2/S3b 的切读者范围，本批不碰。
3. **并发语义**：写面走底座事务（WAL＋busy_timeout），并发派单靠写锁排队——沿用 S1 口径，
   本批未新造阈值。共享库 `~/.sih/sihankor/ledger.sqlite` 同时承载四条流，租约流与
   其余流的争用由底座排队消化。
4. **押金面读数不变**：`deposit_max_active=12` 的计数与切库前同口径（同一批租约、同一折叠规则），
   迁移后现势读数与文件面一致（62 张），无行为漂移。

## 七、变更清单

| 件 | 性质 | 规模 |
|---|---|---|
| `py/lease.py` | 改：默认账读写走 SQLite 流 `lease`；旧账只读＋首次自动导入；字段闭集校验原处不动 | 142＋／8− |
| `runtime/tests/test_lease_ledger_db.py` | 新：五型十二题（写／读／迁移／显式路径／负例） | 新件 12 题全绿 |
| `core/law/lease.ndjson` | **一字未改**（只读史） | 0 |
| `py/ledgerdb.py`／`py/taskbook.py`／`py/enforcement_registry.py`／`py/roadmap_view.py` | 未碰 | 0 |

提交：`458d7d4`（单笔；钩子真跑绿：核签／Lean 骨架／潮汐事务／铭牌／执法登记／手册续鲜）。
未并 master、未 push。
