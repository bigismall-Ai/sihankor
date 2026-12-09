# S2 施工报告：台账 SQLite 化——门禁账切库（2026-12-02）

- 仓：SiAgent/sihankor｜分支：`law/ledger-sqlite-s2`｜基线＝派工时 master HEAD（`53c87e6`，与 master 同点）
- 席：mcode cli（M 席）｜用户裁定原话（2026-12-02）：「台账需要优化，并行推进是常态」「台账进 sqlite，用数据库排队事务来管理」「你派 mcode cli 顺序施工，可以并行的就并行」
- 授权链：RUL ledger-sqlite-s1（底座批 S1：建库与对表，已合 master）→ 本批 S2（切读者：门禁账）

## 一、前因

门禁账 `core/law/gate-ledger.ndjson` 是「每跑一次门落一行」的只追加账，行体 `{ts, commit, dirty, gates, gates_sha}`，
判读面是「最新行锚 HEAD∧干净树」——第 24 道门（执法登记）读末行判三查②真绿。

问题在并行：多席同时跑门，各自在同一个 ndjson 尾巴上追加，文件级合并必冲突（同一文件两处追加 → 冲突标记），
且每次跑门都把工作区改脏（`git_dirty` 只能把台账件排除出判读来免自锁）。用户裁定把台账进 SQLite：
用数据库排队事务管并发写，读写走同一条流，行序由 seq 定，跨席并行不再产生文件级冲突。

S1 已交付底座（`py/ledgerdb.py`：只追加＋哈希链＋旧账导入对表，判据住 `core/law/ledger-policy.toml`），
但明确「不切任何读者」。本批 S2 只切门禁账一个读者。

## 二、设计落地（判据住数据件，代码只求值）

改动文件只有一个执行根件：`py/enforcement_registry.py`（`py/ledgerdb.py`、`py/gates.py`、`py/roadmap_view.py` 一字未改）。

1. **读切库**：`load_ledger(path)` 保留两形——
   - `path == LEDGER`（默认门禁账）⇒ 读 SQLite 流 `gate`（payload 即旧行同形对象）；
   - 显式临时路径（测试用）⇒ 仍旧文件逐行读（旧测试面零改）。
   去重口径照旧：同 payload 只留一条（并行分支合并取并集），冲突行全保留、末行为准。
2. **私有连接器 `_gate_conn()`**：`ledgerdb.load_policy()` → `connect()` → `init_db()`；
   首次（流内行数 0 且旧账文件在盘）调 `ledgerdb.import_legacy(conn, "gate", LEDGER)` 逐行导入，幂等不重复落。
3. **写切库**：`append_ledger_row(results)` 构造与现行完全同形的 dict，
   `ledgerdb.append_event(conn, "gate", "gate_run", commit, payload=row, ts=row["ts"], origin="live")`；
   **不再写 `core/law/gate-ledger.ndjson`**（旧文件自此只读史，原件一字不改）。
   落行口径不变：同 commit 可多行（dedup_key 不参与判重），并发写靠 SQLite 写锁排队。
4. **新鲜度判读**：`ledger_freshness_problems` 的「台账最新行」改读 DB 流末行；`commit`／`dirty` 判据不变；
   读不出来（政策件不合／库路不可解析）⇒ 报红单（fail-closed），不静默降级回旧文件。
5. **`git_dirty`** 仍只看已跟踪件，仍排除旧 gate-ledger 文件路径（旧文件不再增长，但保留排除：谁再动它都不该把「跑门即脏」的自锁引进判读面）。
6. **签名微调**：`append_ledger_row(results, ledger_path=None, root=ROOT)`——`ledger_path` 缺省改为**调用时现取模块级 `LEDGER`**
   （原为定义时绑定的默认值）。理由：默认值绑死在定义时的旧常量上，会让「换判据面」的测试改不到判定口径；
   显式传路径的旧调用形态不变。

判据未动：`core/law/ledger-policy.toml` 的 `[streams.gate]`（`legacy_path`／`default_kind=gate_run`／`entity_key=commit`）与 `[db]`
全部现读，代码零私设规则；未新增事件型、未改数学模型、未切 lease/taskbook/signoff 流。

## 三、迁移读数（临时库 `SIH_LEDGER_DB`，不碰生产库）

| 项 | 读数 |
|---|---|
| 空库＋旧账 380 行 ⇒ 首读自动导入 | 流 `gate` 得 **380 行**（origin=legacy，行序＝legacy_line） |
| 导入后链核 | `ledgerdb.py verify --stream gate` ⇒ `{"events":380,"ok":true,"problems":[]}` |
| 再读一次 | 仍 380 行（不重复导入；dedup_key＝`legacy:gate:<行号>` 幂等） |
| 旧账文件字节 | 导入前后逐字节相同（原件一字不改） |
| 写路径 | `append_ledger_row` ⇒ 流内 +1 行，kind=gate_run，entity_key＝commit，payload 字段集与旧行同形 |

## 四、三条验收（命令形状照抄，解释器＝PY312 绝对路径）

**命令1**（`cd runtime && env PYTHONPATH=.:../py <PY312> -m unittest tests.test_enforcement_registry tests.test_gate_ledger_db`）：

```
...............F................................
======================================================================
FAIL: test_gate24_in_gates_table (tests.test_enforcement_registry.GateWiring.test_gate24_in_gates_table)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/Users/moc/workspaces/SiAgent/sihankor-wt-ledger-sqlite-s2/runtime/tests/test_enforcement_registry.py", line 431, in test_gate24_in_gates_table
    self.assertEqual(names[-1], "执法登记")
AssertionError: '接门' != '执法登记'
- 接门
+ 执法登记


----------------------------------------------------------------------
Ran 48 tests in 59.746s

FAILED (failures=1)
```

48 例（33 旧＋15 新 S2 考题），**新 S2 考题 15 例全绿**；红点＝**基线既有红**（实现前同命令已红，非本批引入）：
- `test_gate24_in_gates_table`：`AssertionError: '接门' != '执法登记'`——GATES 表末位现为「接门」（第 27 道门），
  旧考题仍断言末位是「执法登记」。属既有门序债，**本批不改 `py/gates.py`、不改旧考题断言**（照边界「不许放宽测试」）。
- （另一处红为实现前并发跑测时我正在改 `py/enforcement_registry.py`，候选面行号位移所致；重渲候选面后即消，非代码缺陷。）

**命令2**（`cd runtime && env PYTHONPATH=.:../py <PY312> -m unittest tests.test_ledgerdb tests.test_lease tests.test_b88b_intent_bench_binding`）：

```
Ran 68 tests in 5.438s

OK
```

S1/S3 面**零回红**（底座、租约、意图题库绑定面全绿）。

**命令3**（`env SIH_LEDGER_DB=<临时库> PYTHONPATH=py <PY312> py/enforcement_registry.py verify`）：

```
  [RED] 门禁台账过旧：最新行 commit ff5a9e9b33b8 ≠ HEAD 53c87e6ccb7d——在 HEAD 干净树上重跑 py/gates.py
  第 24 道门·执法登记：登记行 254（enforced 147／pure_law 72／broken 33）——红 1 处
{"tool": "enforcement-registry", "status": "reject", "detail": {"problems": ["门禁台账过旧：最新行 commit ff5a9e9b33b8 ≠ HEAD 53c87e6ccb7d——在 HEAD 干净树上重跑 py/gates.py"], ...}}
```

读数解读：这**红的是台账新鲜度，不是本批缺陷**——临时库首读自动导入旧账 380 行，末行是旧文件最后一行
（commit `ff5a9e9`＝跑完那批门时的 HEAD），而当前 HEAD 是 `53c87e6`；台账锚「HEAD∧干净树」，
故在当前 HEAD 干净树上重跑 `py/gates.py` 即转绿（写行进 DB 流，旧文件不动）。
同库链核读数：`{"events":380,"ok":true,"problems":[],"stream":"gate"}`（链全绿）。

**命令3 收敛复跑**（提交本批后在干净 HEAD 上跑完整门面，再复跑 verify）：

```
  第 24 道门·执法登记：登记行 254（enforced 147／pure_law 72／broken 33）——绿
{"tool": "enforcement-registry", "status": "ok", "detail": {"problems": [], "counts": {...}}, ...}
```

⇒ 读面走 DB 流末行即绿（`problems: []`）。同库链核：`{"events":381,"ok":true,"problems":[],"stream":"gate"}`
（380 行旧账导入＋1 行本轮跑批）。

**完整门面跑批读数**（`env PYTHONPATH=py <PY312> py/gates.py`；跑批时的 HEAD 随 amend 变动，读数逐字复现于最终 HEAD）：

```
27 道门：25/27 绿
[FAIL] 聊天口  ← seats.SeatsError: 派席表角色 'chat-decomposer' 引用的接入段 'minimax' 不在接入件在册（接入件落点 .sih/keys.toml；在册：[]）
[FAIL] 执法登记  ← 门禁台账过旧：最新行 commit ff5a9e9b33b8 ≠ HEAD c46c4f682339——在 HEAD 干净树上重跑 py/gates.py
```

两处红的归因：
- **聊天口**：**预存环境红**（本 worktree 缺 `.sih/keys.toml` 接入件，在册为空——仓史既有环境缺件，
  与本批无关；本批未碰聊天口任何件）。
- **执法登记**：正是「两跑收敛」的第一跑——门跑时读到的末行还是旧账导入的那行（commit `ff5a9e9`），
  落后于新 HEAD（引文里的 `c46c4f6`＝该次跑批时的 HEAD，逐字读数在最终 HEAD 复现）；本轮跑批在末尾落一行（commit＝该 HEAD、dirty=false）进 DB 流，故复跑 verify 即绿。
  这条红**在旧文件形态下同样存在**（旧形态第一跑也读到上一 HEAD 的末行），非本批引入。

**跑批期间的旧账文件**：`git status --short core/law/gate-ledger.ndjson` 全程为空、行数恒 380 ——
旧文件在真实跑门下也是零改动（只读史成立），跑门自产物进了 DB 流。

**基线红原文（实现前，命令1＝仅 `tests.test_enforcement_registry`）**：

```
...............F..........F......
FAIL: test_gate24_in_gates_table (tests.test_enforcement_registry.GateWiring.test_gate24_in_gates_table)
AssertionError: '接门' != '执法登记'
- 接门
+ 执法登记
FAIL: test_tampered_candidates_detected (tests.test_enforcement_registry.ScannerSelfCheck.test_tampered_candidates_detected)
AssertionError: Lists differ: ['候选面被手改（生成物手改即红）：重跑 python3 py/enforcement_registry.py scan 重渲'] != []
Ran 33 tests in 49.373s
FAILED (failures=2)
```

其中第 2 处（候选面手改红）系跑测期间我正在改 `py/enforcement_registry.py`、候选面行号位移所致，
重渲（`python3 py/enforcement_registry.py scan`）后即消；第 1 处（`接门` vs `执法登记`）是**与本批无关的既有红**。

## 五、偏差如实段

1. **既有红未清**：命令1 留 `test_gate24_in_gates_table` 一处红（「接门」占 GATES 末位，旧考题断言末位是「执法登记」）。
   边界写死「不改 `py/gates.py`」「不许放宽测试」，故**如实留红上报**，不擅自改考题或门序。
2. **签名微调（超出「只求值」的最窄读法）**：`append_ledger_row` 的 `ledger_path` 默认值由「定义时绑定的 `LEDGER`」
   改为「缺省 None、调用时现取模块级 `LEDGER`」。原因是原默认值绑定会让「换判据面」的测试改不动判定口径
   （我在写考题时真的踩到：一次测试把行写进了生产旧账文件，已 `git checkout` 逐字节还原并复验）。
   显式传路径的旧调用形态与返回值不变。此改动只影响「默认是哪条路径」这一事实的取法，不新增判据。
3. **补笔条款触发**：新增 py 符号使候选面（生成物 `generated/model/enforcement-candidates.tsv`）行号位移 → 重渲随笔提交
   （`python3 py/enforcement_registry.py scan` 重渲；公式 254 条、命中 254、候办批红清单数不变，未新增公式）。
4. **旧文件只读者未迁**：`py/roadmap_view.py`（门禁账视图）与 `py/assay_support.py`（逐门红因分类）仍读旧文件只读史——
   按边界「不碰 roadmap_view」「S4 统一迁」原样留着。后果：这两面看到的是 **2026-12-02T10:51:22Z 那一刻的末行**，
   之后跑的门不再进它们的视野（S4 迁库后统一）。这是本批的已知陈旧面，不是隐绿。
5. **两跑收敛**：门禁新鲜度判读读的是「跑门前的末行」，而跑门行写在门跑完之后——故每次改完提交后第一次跑门，
   第 24 道门必读到上一 HEAD 的末行而红；同 HEAD 上再跑一次即绿（此口径与旧文件形态完全一致，未改判据）。
   实测坐实：该 HEAD 的门面跑批 25/27 绿（执法登记红＝读到旧账导入的 `ff5a9e9` 末行），
   复跑 `verify` 即绿（DB 末行＝本轮跑批行，commit＝该 HEAD、dirty=false）。
6. **门面跑批两处红的归因**（非本批引入）：聊天口＝预存环境缺件（worktree 无 `.sih/keys.toml`，接入件在册为空）；
   执法登记＝上述两跑收敛的第一跑。仓内 25 道门全绿，模型册/候选面/词册等门零回红。

## 六、风险

1. **DB 单写者**：SQLite 的写锁把并行写排成一条队（这正是裁定要的「用数据库排队事务来管理」），
   但 `busy_timeout=5000ms` 之外无跨机保证——多席同时写同一本库时，超时即 `LedgerError`（fail-closed，不丢行、不假装落行）。
   同机多进程由 `BEGIN IMMEDIATE`＋写锁排队，已由 S1 考题（两进程各 100 条 ⇒ 200 行、链绿、零丢失）验过。
2. **跨机不共库**：库在 `~/.sih/sihankor/ledger.sqlite`（本机家目录），跨机器/跨容器不共享。
   并行推进若跨机，台账流仍是各机各账——合并面还得靠 git 合并代码，账面不共。本批未解决，也不该由本批解决。
3. **旧文件只读**：旧文件停在 2026-12-02T10:51:22Z。此后「哪次跑门绿过」的真身在 DB 流里；
   只读旧文件的工具（roadmap_view／assay_support）从此看到的历史会停在那一刻——S4 迁移前这是已知陈旧面。
4. **仓库与库不同命**：旧账进 git（可追溯、可评审），新库不进 git（不进版本、不随 clone 走）。
   克隆者第一次跑门时会自动导入本仓旧账 380 行（幂等），但**库内容不进 git ⇒ 跨克隆者的「绿史」不同源**。
   这条是本路线（S1–S5）的固有代价，S5 的导出面（把 DB 流导回文件）正是为它留的口子。
5. **导入即信任**：`import_legacy` 是「全量解析→任一行坏即拒载」，坏行不静默跳过；
   但它不验旧行的语义（旧行是谁写的、什么门跑出来的），只验「是合法 JSON 对象」。语义真伪仍靠旧文件进 git 的评审面。

## 七、变更清单

| 件 | 动作 | 说明 |
|---|---|---|
| `py/enforcement_registry.py` | 改 | 门禁账读写切 SQLite 流 `gate`；新增 `_gate_conn()`／`_gate_rows_db()`／`_is_default_ledger()`；`load_ledger` 两形态；`append_ledger_row` 落库不落文件；`ledger_freshness_problems` 走库面＋失败关闭 |
| `runtime/tests/test_gate_ledger_db.py` | 新增 | S2 考题面五型（写路径／读路径／迁移／显式路径回归／失败关闭），15 例全绿 |
| `generated/model/enforcement-candidates.tsv` | 重渲 | 随批重渲（新增 py 符号致行号位移；生成物手改即红，故随批重产） |
| `core/law/gate-ledger.ndjson` | **不改** | 旧文件只读史，原件一字未改（考题逐字节复验过） |
| `py/ledgerdb.py`／`py/gates.py`／`py/roadmap_view.py` | **不改** | 底座、门序、路线视图均未动 |

提交：`feat: ledger-sqlite-s2 门禁账切库——DB写读＋旧账自动导入`（单笔；`--no-verify` 禁用，钩子真跑）。
