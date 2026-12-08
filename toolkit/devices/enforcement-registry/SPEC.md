# enforcement-registry 设备实现契约（执法登记册（给每条法条立执法牌）·P3-B11-OPENINGS 开口面）

> 元数据：`draft@78005f88`；`production_consumer=false`；设备卡：`toolkit/devices/enforcement-registry/card.toml`。
> 规格回指：`SIH-SPEC-governance-enforcement-registry@draft`。
> 本文件描述 `card.toml` 所声明设备的实现契约，**不新增核心规范**，不修改 `core/law/`、数学模型、政策或既有裁定。

## 1. 身份与边界

- 设备：`enforcement-registry`（执法登记册（给每条法条立执法牌））；所有者上下文：`governance`；阶段：`candidate`。
- 职责：执法登记册：扫描器出候选、三态登记、三查对表、门禁台账判读；**P3-B11-OPENINGS 新增可传仓根与账路的判读面与门禁账读写面**。
- 非目标：不判法、不定政策（判据住 `core/law/enforcement-registry.toml`）；不写生产门禁账 `core/law/gate-ledger.ndjson` 的内容（只读史）；不代门表跑门。

## 2. 开口面（逐子命令契约——注册表 usage 行只到命令级，逐子命令契约住此）

三面（`python3 py/enforcement_registry.py <子命令> …`）。回执一律末行单行 JSON，信封同其余设备：`{"tool":"enforcement-registry","status":…,"detail":{…},"forms_pending":[]}`。

| 子命令 | 参数 | 回执（detail 形状） | 只读/写 | 可指定 |
|---|---|---|---|---|
| `verify-at` | `--registry <登记册> --model-dir <模型目录> --ledger <账路> --candidates <候选面>`（各可缺省＝本仓现值） | `{"registry":…,"model_dir":…,"ledger":…,"problems":[…],"counts":{…}}` | **只读** | 登记册＋模型目录＋账路＋候选面 |
| `ledger-read` | `--ledger <账路>` | `{"ledger":…,"rows":N,"events":[…]}` | **只读** | 账路 |
| `ledger-append` | `--ledger <账路> --results <json>` | `{"row":{"ts":…,"commit":…,"dirty":…,"gates":{…},"gates_sha":…}}` | **写**（只追加） | 账路 |

既有子命令：`scan`／`stats`／`verify`／`--staged`（命令级面）。

### 2.1 边界与失败语义

1. **`verify-at` 的判读面读不了即红**（fail-closed，防 jam）：登记册缺件／坏件 → `status="reject"` 带红单，不返回空结果冒充绿。同一判读面下 `verify-at` 与既有 `verify` 的结论一致（不另立一套口径）。
2. **`ledger-read` 的账路缺件即红**（不当空账读）；默认门禁账走 SQLite 流 gate，显式路径走文件读法（既有口径不变）。
3. **`ledger-append` 是纯写面**：只追加；`--results` 非法 JSON／非对象即红；缺 `--results` 即用法错。
4. 失败时 `status="reject"` 且退出码非零。

### 2.2 替身后端注入口（D2：进程级）

跨进程边界**不可能**注入 Python 可调用对象 ⇒ 替身＝**登记册／模型目录／账路本身**：

- 替身判读面：`--registry`／`--model-dir`／`--ledger`／`--candidates` 指到替身件即替身（判读全在给的面上做，不碰仓内法源）。
- 替身账路：`--ledger` 指到临时件即替身门禁账（测试面即如此用：不碰生产门禁账）。
- 跨进程不注入 Python 回调（不可能，见设计件 D2）。

## 3. 输入契约

- `--registry`：登记册路径（判读面）。缺省＝仓内 `core/law/enforcement-registry.toml`。
- `--model-dir`：模型书目录（公式面）。缺省＝仓内 `core/mathematical-model`。
- `--ledger`：门禁台账路径。缺省＝仓内默认门禁账（走 SQLite 流 gate）。
- `--candidates`：候选面路径（生成物新鲜度判读）。缺省＝仓内 `generated/model/enforcement-candidates.tsv`。
- `--results`：各门结果映射（JSON 对象；写面用）。
- 判据一律现读 `core/law/enforcement-registry.toml`（数据件），代码零私设规则。

## 4. 输出契约

- 末行单行 JSON（`tool/op/status/detail/forms_pending`）；人读内容在前。
- 退出码：`0`＝ok；`1`＝红；`2`＝用法错。

## 5. 入口与依赖

- 入口：`py/enforcement_registry.py`（注册表 `enforcement-registry` 行）；只依赖共享底座 `root`（经引导件取仓根与逻辑路径）。
- 依赖声明（`card.toml` 的 `depends_on`）：`root`（shared）。

## 6. 验收契约

- 验收命令（`card.toml` 的 `acceptance_cmd` 唯一执行入口）：`runtime/tests/test_enforcement-registry_openings.py`（八例：判读面回执带出判在哪／登记册缺件即红／与既有 verify 结论一致；账路读回追行／账路缺件即红；写面行形／坏 JSON 即红／缺参数即用法错）。
- 设备既有用例面不在本卡验收面内。

## 7. 兼容与变更

- 本设备在 P3 链上的源码位置仍是 `py/enforcement_registry.py`（K-P2 迁移未做）。
- 改输入、输出、退出码、入口、依赖或验收命令时，先改权威规格与 `card.toml`，再改实现与测试。
- 逐子命令契约只住本 SPEC；注册表 `enforcement-registry` 行的 `usage` 只到命令级（不改）。
