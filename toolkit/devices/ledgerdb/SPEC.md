# ledgerdb 设备实现契约（台账 SQLite 底座·P3-B11-OPENINGS 开口面）

> 元数据：`draft@78005f88`；`production_consumer=false`；设备卡：`toolkit/devices/ledgerdb/card.toml`。
> 规格回指：`SIH-SPEC-records-ledgerdb@draft`。
> 本文件描述 `card.toml` 所声明设备的实现契约，**不新增核心规范**，不修改 `core/law/`、数学模型、政策或既有裁定。

## 1. 身份与边界

- 设备：`ledgerdb`（台账 SQLite 底座）；所有者上下文：`records`；阶段：`candidate`。
- 职责：台账 SQLite 事务底座——只追加＋哈希链＋旧账导入对表；**P3-B11-OPENINGS 新增事件级读面／写面（可指定账路）**。
- 非目标：不判法、不定政策、不切任何读者（现有读者 gate/lease/taskbook/signoff 的读写一行不改）；不管理生产库授权（授权由 `SIH_LEDGER_WRITE_AUTHORIZED` 环境变量与底座既有闸管）。

## 2. 开口面（逐子命令契约——注册表 usage 行只到命令级，逐子命令契约住此）

三面（`python3 py/ledgerdb.py <子命令> …`）。回执一律末行单行 JSON，信封同其余设备：`{"tool":"ledgerdb","status":…,"detail":{…},"forms_pending":[]}`。

| 子命令 | 参数 | 回执（detail 形状） | 只读/写 | 可指定 |
|---|---|---|---|---|
| `events` | `--db <账路>`（缺省＝政策缺省库）`[--stream <流>]` | `{"db":…,"count":N,"rows":[{"seq","ts","stream","kind","entity_key","payload","prev_hash","hash","origin","legacy_line","dedup_key"}]}` | **只读** | 账路（`--db`） |
| `append` | `--db <账路> --stream <流> --kind <型> --entity <键> --payload <json>` `[--ts <时戳>]` | `{"db":…,"stream":…,"kind":…,"entity_key":…,"seq":N,"hash":…}` | **写**（只追加、接哈希链） | 账路（`--db`） |
| `policy` | 无 | `{"streams":[…],"chain":{…},"db":{…}}` | **只读** | —（现读仓内政策件） |

既有子命令：`init`／`import`／`verify`（命令级面不变）。

### 2.1 边界与失败语义

1. **`events` 是纯只读面**：走只读连库（`mode=ro`＋`query_only=ON`）——**库不在盘即红**（不静默建空库、不建表）；流名不在政策声明内即红。
2. **`append` 是纯写面**：只追加（同流接链）；`--payload` 非法 JSON 即红；流名越政策声明即红；写入口的授权闸照底座既有口径（缺省库未授权时拒写）。
3. **`policy` 不连库**：只读仓内政策件，不落任何盘面。
4. 三面的回执**失败时 `status="reject"` 且退出码非零**；不返回空结果冒充成功。

### 2.2 替身后端注入口（D2：进程级）

跨进程边界**不可能**注入 Python 可调用对象 ⇒ 替身＝**账路本身**：`--db` 指到临时库即替身库（测试面即如此用：库路一律显式临时路径，不碰生产库 `~/.sih/sihankor/ledger.sqlite`）。

## 3. 输入契约

- `--db`：账路（文件路径）。缺省＝政策件 `[db].default_path`（经环境变量 `SIH_LEDGER_DB` 覆盖）。
- `--stream`：流名，须在政策件 `[streams]` 声明内。
- `--kind`／`--entity`：事件型与实体键（写入面）。
- `--payload`：事件载荷 JSON 文本（写入面；解析失败即红，不吃半截）。
- 判据一律现读 `core/law/ledger-policy.toml`（数据件），代码零私设规则。

## 4. 输出契约

- 末行单行 JSON（`tool/status/detail/forms_pending`）；人读内容在前。
- 退出码：`0`＝ok；`1`＝红（链红／闭集越型／读面失败）；`2`＝用法错。

## 5. 入口与依赖

- 入口：`py/ledgerdb.py`（注册表 `ledgerdb` 行）；只依赖共享底座 `root`（经引导件取仓根与逻辑路径）。
- 依赖声明（`card.toml` 的 `depends_on`）：`root`（shared）。

## 6. 验收契约

- 验收命令（`card.toml` 的 `acceptance_cmd` 唯一执行入口）：`runtime/tests/test_ledgerdb_openings.py`（十一例：读面行形／流过滤／缺库即红不建空库／流越闭集即红；写面行形／链相接／流越闭集即红／坏 payload 即红／缺参数即红；政策面流声明＋链参数／不落盘）。
- 底座本身的七型考题在 `runtime/tests/test_ledgerdb.py`（不在本卡验收面内）。

## 7. 兼容与变更

- 本设备在 P3 链上的源码位置仍是 `py/ledgerdb.py`（K-P2 迁移未做；`core/paths.toml` 键 `file_py_ledgerdb_py` 的 target 是 `toolkit/devices/ledger/src/ledgerdb.py`）。
- 改输入、输出、退出码、入口、依赖或验收命令时，先改权威规格与 `card.toml`，再改实现与测试。
- 逐子命令契约只住本 SPEC；注册表 `ledgerdb` 行的 `usage` 只到命令级（不改）。
