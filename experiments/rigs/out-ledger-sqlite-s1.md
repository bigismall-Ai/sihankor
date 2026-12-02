# 台账 SQLite 化 S1 报告（建库与对表）

- 仓：SiAgent/sihankor｜分支：`law/ledger-sqlite-s1`｜基线：`78d7db2`（＝派工时 master HEAD）
- 批次：tb 施工微批「台账 SQLite 化 S1（建库与对表）」｜日期：2026-12-02｜席：mcode cli（M 席）
- 范围：只交付库与对表物证，**不切任何读者**；不改数学模型、不动 `core/mathematical-model/**`、不改任何既有账文件内容。

---

## 一、前因

治理台账底座原是共享 NDJSON 文件（`core/law/gate-ledger.ndjson`、`lease.ndjson`、`taskbook-runs.ndjson`、`signoffs.ndjson`），
写手靠「读全文 → 算 prev/hash → 追加一行」的读改写序列串行化。并行推进是常态时，这条序列就是冲突面：
两席同时落账会撞链、撞行，且各写手各算一遍链——链口径散在四处代码里，不是单一事实源。

用户裁定原话（2026-12-02）：「台账需要优化，并行推进是常态，你有什么方案？」
「你的方案A就是我很早以前说的台账进sqlite，用数据库排队事务来管理。」
「你派mcode cli顺序施工，可以并行的就并行。」

S1 的分工：**把底座建起来、把旧账导进去、把两面对上表**，读者切换留给 S2。S1 一行读者代码都没动。

---

## 二、设计落地说明

### 2.1 政策件（判据住数据件）

新增 `core/law/ledger-policy.toml`——库路、链头、算法、流声明、旧账字段映射全部现读；代码零私设规则。

| 段 | 键 | 落地值 |
|---|---|---|
| `[db]` | `path_env` / `default_path` / `journal_mode` / `busy_timeout_ms` | `SIH_LEDGER_DB` / `~/.sih/sihankor/ledger.sqlite` / `wal` / `5000` |
| `[chain]` | `genesis` / `algorithm` | `GENESIS-LEDGER` / `sha256` |
| `[streams]` | 四条流 | `gate`／`lease`／`taskbook-runs`／`signoffs`，各带 `legacy_path`＋`kind_key`＋`default_kind`＋`entity_key` |

**装载即验（fail-closed）**：`load_policy()` 对缺段／缺键／多键（键闭集）／算法越闭集／`journal_mode` 越闭集／
旧账路径不在盘／`~` 展开失败，一律抛 `LedgerError`，不返回半份政策。缺 `[db]`、缺 `[streams]`、
缺 `busy_timeout_ms`、`legacy_path` 坏、`default_path` 不可解析、`algorithm="md5"` 六型各有负例（考题型一）。

`kind_key`／`entity_key` 是本批相对批次书的**加法**：旧账行里哪个字段是事件型、哪个是实体键，
属判据，不属代码——代码里不许硬编码「lease 的事件型叫 event」。映射住政策件。

### 2.2 表

```sql
CREATE TABLE events (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,   -- 全库单调序号（并发下由库分配）
    ts          TEXT    NOT NULL,
    stream      TEXT    NOT NULL,                    -- 四流之一
    kind        TEXT    NOT NULL,
    entity_key  TEXT    NOT NULL DEFAULT '',
    payload     TEXT    NOT NULL,                    -- 规范化 JSON 文本
    prev_hash   TEXT    NOT NULL,
    hash        TEXT    NOT NULL,
    origin      TEXT    NOT NULL DEFAULT 'live',     -- live | legacy
    legacy_line INTEGER,                             -- 旧账行号（从 1 起）
    dedup_key   TEXT
);
CREATE UNIQUE INDEX idx_events_stream_dedup
    ON events(stream, dedup_key) WHERE dedup_key IS NOT NULL;   -- 部分唯一：NULL 可多行
```

**部分唯一索引**（`WHERE dedup_key IS NOT NULL`）是本批的一个关键决定：门禁账「同 commit 多行」
必须合法（一次跑批一个 commit 可留多行），而 `dedup_key IS NULL` 在 SQLite 的普通 UNIQUE 约束下
只允许一行——用部分唯一索引把「判重」与「可重复」两件事分开。

### 2.3 只追加（触发器）

```sql
CREATE TRIGGER trg_events_block_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'events 只追加：UPDATE 被拒（账面不可改）'); END;
CREATE TRIGGER trg_events_block_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'events 只追加：DELETE 被拒（账面不可删）'); END;
```

`RAISE(ABORT)` 抛 `sqlite3.IntegrityError`（`sqlite3.DatabaseError` 子类）——负例实测 UPDATE 与 DELETE 均被拒，
且拒后行数不变。**闸可杀，不自证**：考题型三亲手改、亲手删，异常非零退出。

### 2.4 哈希链

```
hash = sha256( prev_hash ‖ canonical_json({stream,kind,entity_key,payload,ts,origin,legacy_line}) )
```

- `prev_hash` ＝**同流**上一行的 hash；首行用 `[chain].genesis`（＝`GENESIS-LEDGER`）。
- `canonical_json` ＝ UTF-8、键序升序、`separators=(",",":")`、非 ASCII 不转义。
- 链承诺的是 **payload 文本**，不是对象语义——链体里入算的是规范化 JSON 文本本身。
- **按流维护**：`append_event` 取的是 `WHERE stream=? ORDER BY seq DESC LIMIT 1` 的 hash，
  不是全库最后一行——四流互不串链。

写入全程在 `BEGIN IMMEDIATE` 事务内：取同流上一行 → 算链 → 插行 → COMMIT。
`isolation_level=None`（手动事务）＋ `busy_timeout`（政策件 5000ms）——并发写入靠 SQLite 写锁排队，
不靠应用层锁。

### 2.5 API（`py/ledgerdb.py`）

| 接口 | 口径 |
|---|---|
| `load_policy(path=None)` | 装载即验；不合即抛 `LedgerError` |
| `connect(db_path=None, policy=None)` | 手动事务＋WAL＋busy_timeout＋synchronous=FULL |
| `init_db(conn)` | 建表＋只追加触发器＋部分唯一索引 |
| `append_event(conn, stream, kind, entity_key, payload, *, ts=None, origin="live", dedup_key=None, legacy_line=None, policy=None)` | 幂等：同 `(stream, dedup_key)` 第二次＝返回已有行、行数不变；`dedup_key=None` 不参与判重 |
| `iter_events(conn, stream=None)` | 按 seq 升序，payload 已解析成对象 |
| `verify_chain(conn, stream, policy=None)` | 返回红单（空＝过） |
| `import_legacy(conn, stream, path, policy=None)` | 两段式：先全量解析（任一行坏即**一行不落**），再逐行入链 |

`append_event` 的幂等判重与插入**同在 `BEGIN IMMEDIATE` 事务内**——判重与落行之间没有可插缝的窗口。

### 2.6 CLI

```
python3 py/ledgerdb.py init   [--db <路径>]
python3 py/ledgerdb.py import --stream <流> --file <旧账文件> [--db <路径>]
python3 py/ledgerdb.py verify --stream <流> [--db <路径>]
```

本批只做 init／import／verify，**不做导出**（导出面在 S5 再议）。输出统一为规范化 JSON 单行回执。

### 2.7 注册

`core/law/cli-registry.toml` 加一行 `[[cli]]`（`name="ledgerdb"`、`in_gates=false`——本批不新增门），
`usage` 与 `py/ledgerdb.py` 头注首行逐字同（`py/guide.py --check` 机械抄查绿）。
`AGENTS.md` 是生成物，随该行重渲（`python3 py/guide.py --agents`），未手改。

---

## 三、四条验收读数（照抄）

解释器：`/Users/moc/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12`

### 验收一（命令1）— 新考题面全绿

```
$ cd runtime && env PYTHONPATH=.:../py <py3.12> -m unittest tests.test_ledgerdb 2>&1 | tail -n 3
----------------------------------------------------------------------
Ran 23 tests in 0.587s

OK
```

### 验收二（命令2）— 既有账读者零回红

```
$ cd runtime && env PYTHONPATH=.:../py <py3.12> -m unittest tests.test_lease tests.test_b88b_intent_bench_binding 2>&1 | tail -n 3
Ran 45 tests in 5.664s

OK
```

（16＋29＝45，与批次书预期一致。）

### 验收三（命令3）— CLI 建库／导入／对表

```
$ env PYTHONPATH=py <py3.12> py/ledgerdb.py init --db /tmp/ledger-s1-demo/ledger.sqlite
{"busy_timeout_ms":5000,"db":"/tmp/ledger-s1-demo/ledger.sqlite","events":0,"journal_mode":"wal","streams":["gate","lease","signoffs","taskbook-runs"]}

$ env PYTHONPATH=py <py3.12> py/ledgerdb.py import --stream gate --file core/law/gate-ledger.ndjson --db /tmp/ledger-s1-demo/ledger.sqlite
{"file":"core/law/gate-ledger.ndjson","imported":375,"lines":375,"reused":0,"stream":"gate","total":375}

$ env PYTHONPATH=py <py3.12> py/ledgerdb.py verify --stream gate --db /tmp/ledger-s1-demo/ledger.sqlite
{"events":375,"ok":true,"problems":[],"stream":"gate"}
```

375 行全量导入（与 `wc -l core/law/gate-ledger.ndjson` 的 375 行一致），链验绿，红单空。

### 验收四（基线红原文照抄）— 实现前无模块

```
$ cd runtime && env PYTHONPATH=.:../py <py3.12> -m unittest tests.test_ledgerdb 2>&1 | tail -n 8
    ^^^^^^^^^^^^^^^
ModuleNotFoundError: No module named 'ledgerdb'

----------------------------------------------------------------------
Ran 1 test in 0.000s

FAILED (errors=1)
```

**取数方式（如实）**：实现前仓内既无 `py/ledgerdb.py` 也无 `runtime/tests/test_ledgerdb.py`，
「命令1」在实现前连测试模块都指不到。上面这段是把 `py/ledgerdb.py` 临时移开（实现后的同一工作树、
同一命令、同一解释器）复现的 ImportError 原样输出——**这是复现，不是实现前实拍的日志**。

---

## 四、偏差如实段

**七条偏差，逐条列明（不藏）**：

1. **并发考题走了两条路径**：批次书原口径是 `multiprocessing`，受阻协议给的替代路径是「两个 subprocess 子进程」。
   实测本机 `multiprocessing` **可用**（显式 fork 上下文跑通；macOS 默认 start method 是 spawn），
   故两条都做：考题型二用 **subprocess**（批次书指定的两进程真并发，`test_10`），
   另加 `test_11` 用 **multiprocessing spawn 上下文** 跑同一断言面（批次书原口径的机制）。
   两型都实测绿。
2. **CLI 加了 `--db <路径>` 显式库路选项**（批次书命令面未列）。依据受阻协议：「测试一律用 `tmp_path`
   显式库路径；生产默认路径只做装载校验不真建（改走显式路径）」。生产缺省路径
   `~/.sih/sihankor/ledger.sqlite` **只经装载校验**（`~` 可展开），**本批未真建**。
3. **验收三的实际命令与批次书命令形状多了 `--db <显式路径>`**（同上原因），读数照抄如上。
4. **`append_event` 多两个可选关键字**：`legacy_line=None`（导入需落旧账行号；UPDATE 被触发器挡死，
   事后补写不可能，只能入表时带上）与 `policy=None`（免得每次现读政策件；缺省仍现读，代码不自设判据）。
5. **政策件比批次书多三个键**：`kind_key`／`default_kind`／`entity_key`（见 §2.1）。
6. **`AGENTS.md` 重渲随笔**：注册表加一行 CLI ⇒ 生成物 AGENTS.md 的「命令面／现数」随之变，
   按补笔条款用 `py/guide.py --agents` 重渲（生成物勿手改；未改叙述模板）。
7. **基线红是复现而非实拍**（见验收四的取数方式说明）。

**零偏差项**：旧账文件内容一字未改；无既有账读者代码改动（`git diff` 面上 `py/lease.py`、`py/taskbook.py`、
`py/signoff.py`、`py/enforcement_registry.py` 全未动）；未动 `core/mathematical-model/**`；
未新增事件型（`kind` 由旧账字段映射或缺省型给出，闭集未被扩）；未改公式、未改见证／Lean；
未并 master、未 push；单笔提交。

---

## 五、风险

1. **SQLite 单写者**：WAL 允许多读单写。并发写的串行化靠写锁＋`busy_timeout`。
   超时即抛 `sqlite3.OperationalError`（database is locked）——**失败关闭，不静默重试、不丢行**。
   现行 `busy_timeout_ms=5000` 对本仓量级（数百行/批）充裕；若将来单批写入上万行，需重标定。
2. **跨机不共库**：SQLite 是单文件库，多机共享一个库文件＝并发写必撞。
   本设计假定**每机一本库**（`SIH_LEDGER_DB` 指根）；跨机聚合要走别的通道（导出／同步），不在 S1 范围。
3. **旧账导入的链口径**：导入行按「原文件行序」建链（`legacy_line` 从 1 起），链头用 `GENESIS-LEDGER`。
   即：**旧账的历史链（lease/signoff 自带的 `prev`/`hash` 字段）不并入本链**——旧链是旧链口径，
   新链是导入序的新链。两条链的关系靠 `origin="legacy"` ＋ `legacy_line` 可追，不靠链本身。
   若日后要求「旧账既有链可验」，那是另一件设计题（S2+ 议）。
4. **`dedup_key` 语义是新引入的**：`live` 行的 `dedup_key` 由调用方给；S1 不切读者，故暂无调用方。
   S2 切门禁账时，`dedup_key` 的粒度（按 commit？按 commit+gates_sha？）必须先定死，否则幂等会误杀合法多行。
5. **后续 S2–S5 的依赖**：S2 切门禁账（读者改读 SQLite）依赖 §2.5 幂等语义与 `kind` 闭集先定死；
   S3/S4 未定；S5 导出面未做（`export` 命令本批明确不做）。**S2 之前必须先有「导出/回放」旁路**，
   否则一旦切读者、旧 NDJSON 与新库双写的过渡期无法对账。
6. **触发器可被绕过**：触发器是库内约束，**挡得住走本模块的写手，挡不住直接开 SQLite 改库的人**
   （考题型五的篡改面正是这么复现的）。这是「只追加」在单文件 SQLite 上的固有边界，
   真正防篡改要靠文件级签名／外部见证（本批不做）。
7. **`synchronous=FULL`**：每次提交 fsync，durability 强、写入较慢。200 条并发追加实测 <0.5s，可接受；
   若量级上去，可考虑 `NORMAL`（牺牲断电级持久性）——政策件未开此口，暂留代码常量。

---

## 六、变更文件清单

| 文件 | 性质 | 说明 |
|---|---|---|
| `core/law/ledger-policy.toml` | **新增** | 台账底座政策件：库路／链头／算法／四流声明／旧账字段映射 |
| `py/ledgerdb.py` | **新增** | 台账 SQLite 底座：建库＋只追加触发器＋哈希链＋幂等追加＋旧账导入＋链验＋CLI |
| `runtime/tests/test_ledgerdb.py` | **新增** | 考题面七型共 23 个用例（政策件 fail-closed／两进程并发（subprocess＋multiprocessing 双路）／只追加触发器负例／幂等／链负例／旧账导入对表／重放确定性） |
| `core/law/cli-registry.toml` | 改 | 加一行 `[[cli]]`（`ledgerdb`，`in_gates=false`），`usage` 机械抄自头注首行 |
| `AGENTS.md` | 改（生成物） | 随注册表重渲（`py/guide.py --agents`），非手改 |
| `experiments/rigs/out-ledger-sqlite-s1.md` | **新增** | 本报告 |

**未改**：任何既有账文件（`core/law/*.ndjson`）、任何既有账读者（`py/lease.py`、`py/taskbook.py`、
`py/signoff.py`、`py/enforcement_registry.py`）、`core/mathematical-model/**`、`core/law/axioms/**`、
`core/law/rulings/**`。

**提交**：`feat: ledger-sqlite-s1 SQLite账底座——事务只追加＋哈希链＋旧账导入对表`（单笔，钩子真跑，未用 `--no-verify`）。

---

## 七、并发锁竞态修复（S1 复审打回）

### 7.1 起因与复现读数

主编排复跑 `runtime/tests/test_ledgerdb.py` 得 23 tests、1 failure：`test_11_multiprocessing_two_processes_append_200_rows_chain_green` 子进程 exit=1，stderr 为 `ledgerdb.LedgerError: 库参数设置失败：database is locked`。原报告 23/23 被判为时序侥幸。本机复现（Python 3.12，worktree `runtime/`，`PYTHONPATH=.:../py`）：

| 复现面 | 轮数 | 结果 |
|---|---|---|
| 修前全量 `tests.test_ledgerdb` | 5 轮 | **3 轮红 / 5**（红率 60%：第 1、3、4 轮） |
| 修前并发类 `tests.test_ledgerdb.ConcurrentAppendTest`（test_10＋test_11） | 10 轮 | **9 轮红 / 10**（仅第 1 轮绿） |

失败现场原样摘录：

```
  File ".../py/ledgerdb.py", line 257, in connect
    raise LedgerError(f"库参数设置失败：{exc}") from exc
ledgerdb.LedgerError: 库参数设置失败：database is locked
```

机制：两进程同时打开**新库**并设 `PRAGMA journal_mode=wal`（从 delete 切 WAL 需独占锁），SQLite 在日志模式切换期可能绕过 busy 处理器直接返回 `SQLITE_BUSY`；当时 `connect()` 先设 journal_mode、后设 busy_timeout，故先手就撞锁、零等待失败。

### 7.2 修法（最小面：仅 `connect`／PRAGMA 设置面）

`py/ledgerdb.py`：

1. 新增 `_setup_connection(conn, db_cfg)`：**先** `PRAGMA busy_timeout=<政策值>`，**再** `PRAGMA journal_mode=<政策值>`，**再** `PRAGMA synchronous=FULL`。
2. 对 `sqlite3.OperationalError` 且消息含 `database is locked` 的设置步骤做**有界重试**：次数／间隔现读政策件 `[db].setup_retry_attempts`／`[db].setup_retry_backoff_ms`（老政策件缺省时用代码同名缺省值 10／50ms）；非锁类错误不重试、原样抛。
3. 重试耗尽仍 **fail-closed**：抛 `LedgerError("库参数设置失败（database-is-locked 重试 N 次耗尽）…")`，不吞、不无限重试。
4. `journal_mode` 返回模式必须等于政策值，否则拒载（堵「WAL 设置失败被静默降级」路径）。
5. `core/law/ledger-policy.toml` `[db]` 声明两新键：`setup_retry_attempts = 10`、`setup_retry_backoff_ms = 50`；装载校验把 `[db]` 键集放宽为「必选四键＋可选两键」，未知多键仍拒，两键类型／范围校验（attempts≥1、backoff≥0）。

**未改**：测试断言（200 行、seq 连续、链绿、每 tag 100 行）、政策件既有判据、链算式、写入事务，未新增任何通用阈值面。

### 7.3 修后读数

| 复跑面 | 轮数 | 结果 |
|---|---|---|
| 全量 `tests.test_ledgerdb` | 10 轮 | **10/10 全绿**（每轮 23 tests，约 0.50–0.64s） |
| 并发类 `ConcurrentAppendTest`（修后先行） | 10 轮 | **10/10 全绿** |
| 并发类加压 | 20 轮 | **20/20 全绿** |
| `tests.test_lease tests.test_b88b_intent_bench_binding` | 1 轮 | **45 tests OK**（零回红） |
| CLI 手跑（临时库） | `init`／`import gate`／`verify gate` | `init` exit=0（journal_mode=wal）；`import` 375/375 行；`verify` `{"ok":true,"events":375,"problems":[]}` |

### 7.4 风险与边界

1. **锁重试上限**：`attempts=10`、`backoff=50ms` ⇒ 重试睡眠上限 9×50ms＝450ms；每次尝试内另有 `busy_timeout_ms=5000` 的排队等待（若走 busy 处理器）。持续超限的锁（如外部进程长事务）仍会 fail-closed 抛 `LedgerError`——不降级、不丢行、不无限重试；调参只改政策件两键。
2. **政策件两新键**：`setup_retry_attempts`／`setup_retry_backoff_ms` 是 `[db]` 可选键（老政策件不写走代码缺省值，在册件已显式声明）；`[db]` 其余键闭集不变。
3. **重试范围**：只覆盖 `connect()` 的 PRAGMA 设置面；`init_db`／`append_event` 的并发写排队仍靠 `busy_timeout`，本轮读数该面未回红，未加额外重试。
4. **本修复为第二笔追加提交**：`fix: ledger-sqlite-s1 并发开库busy重试——database-is-locked收口`；首笔 `feat:` 提交不动。

---

## 八、模型覆盖登记（ledgerdb provisional）

### 8.1 起因

S1 收稿抓到真缺口：新工具 `ledgerdb` 已进 CLI 注册册（工具扫描面自动包含它），但未进模型覆盖册
`core/law/model-coverage.toml`——机器判为「未经允许的代码写入」红牌，连带 `tests.test_memory_law::test_seven_units_left_yellow`
红（该考卷断言 `out["red"] == []`）、真机运行时门红、执法登记级联红。

复现（登记前）：`tests.test_memory_law` 15 例 1 红，红单为
`[{'name': 'ledgerdb', 'kind': 'tool', 'reason': '未经允许的代码写入：不在法源通行证册'}]`；
`py/model_coverage.py` 读数「红 1 件」。

### 8.2 登记内容（先码后法挂黄牌）

`core/law/model-coverage.toml` 追加：

```toml
[[unit]]
name = "ledgerdb"
kind = "tool"
coverage = "provisional"
reason = "S1 基建：治理台账 SQLite 底座（事务只追加＋哈希链＋旧账导入）；数学模型沿用既有 append/hash 公理，法条锚待 S2+ 补"
since = "2026-12-02"
```

**黄牌归属**：`tool/ledgerdb`（provisional），落「待补法清单」，挂牌日 2026-12-02（读数挂牌 0 天）；
非绿、非红——过但报，等 S2+ 补 fact／ruling 锚后换绿。

**`[scan].policy_files` 未动**：`core/law/ledger-policy.toml` 不进政策扫描面——其 `[db]`／`[chain]`／`[streams]`
是库参数与数据声明而非机关判据段，扫进来会把三段误当政策机关扫成红。`ledgerdb` 的工具面已由
`core/law/cli-registry.toml` 在册覆盖（首笔 feat 提交已登记），无需另扩扫描面。

### 8.3 登记后读数

| 复跑面 | 结果 |
|---|---|
| `tests.test_memory_law` | **15/15 绿**（`red=[]`） |
| `py/model_coverage.py` | **红 0**：绿(fact) 188／绿(ruling) 29／黄 87／升级清单 29；`ledgerdb` 在待补法清单（黄牌） |
| `py/runtime_tests.py`（真机运行时门） | **46/46 绿**（python 3.12.13，zstd true，failed=[]） |
| `tests.test_ledgerdb` | **10/10 轮全绿**（23 tests/轮） |

黄牌总数 86→87（`ledgerdb` 一件），随批增长，考卷不锁全局总数；升级清单仍 29 件（provisional 不入升级清单，
只有 ruling 锚机关入队）。

### 8.4 风险与边界

1. **黄牌是过渡态不是终态**：`provisional` 过但报，S2+ 补上执法登记册 fact 锚或真裁定锚后须换 `modeled`；否则黄牌长期挂账（机器逐次报「待补法」）。
2. **扫描面未扩**：`ledger-policy.toml` 仍在扫描面外；若日后要求政策判据段也上通行证面，须先扩 `[scan].policy_files` 并同步处理 `db`/`chain`/`streams` 段名（否则误红），属另一次裁定。
3. **本登记为第三笔追加提交**：`fix: ledger-sqlite-s1 模型覆盖登记ledgerdb provisional——先码后法挂牌`；前两笔提交不动。
