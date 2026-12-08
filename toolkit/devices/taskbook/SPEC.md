# taskbook 设备实现契约（任务书闸（派工前 lint 闸＋收口 close 闸＋派单 dispatch／收稿 collect 全链）·P3-B11-OPENINGS 开口面）

> 元数据：`draft@78005f88`；`production_consumer=false`；设备卡：`toolkit/devices/taskbook/card.toml`。
> 规格回指：`SIH-SPEC-work-orchestration-taskbook@draft`。
> 本文件描述 `card.toml` 所声明设备的实现契约，**不新增核心规范**，不修改 `core/law/`、数学模型、政策或既有裁定。

## 1. 身份与边界

- 设备：`taskbook`（任务书闸（派工前 lint 闸＋收口 close 闸＋派单 dispatch／收稿 collect 全链））；所有者上下文：`work-orchestration`；阶段：`candidate`。
- 职责：任务书闸：派工前 lint 闸＋收口 close 闸＋派单 dispatch／收稿 collect 全链；**P3-B11-OPENINGS 新增替身后端注入（进程级）与可指定账路的运行账读写面**。
- 非目标：不判法、不定政策（判据住 `core/law/taskbook-policy.toml` ＋ `core/law/redblue-tool.toml`）；不自动 push／不自动合并；不代红蓝件做对表。

## 2. 开口面（逐子命令契约——注册表 usage 行只到命令级，逐子命令契约住此）

四面（`python3 py/taskbook.py <子命令> …`）。回执一律末行单行 JSON，信封同其余设备：`{"tool":"taskbook","op":…,"status":…,"detail":{…},"forms_pending":[]}`。

| 子命令 | 参数 | 回执（detail 形状） | 只读/写 | 可指定 |
|---|---|---|---|---|
| `dispatch`（既有面扩参） | 增 `--backend-policy <后端策略件>`（＋既有 `--backend <型> --repo --seat --branch --type --model --rerun-of --policy`） | 既有 `dispatch` 回执（`run_id`／`branch`／`worktree`／`backend`／`session_pid`／`output_file`） | 写（建场·签约·落账） | 替身后端（后端策略件） |
| `runs`（既有面扩参） | 增 `--ledger <账路>`（＋既有 `--repo --policy`） | 既有 `runs` 回执（`rows`／`by_event`／`runs`） | 只读 | 账路 |
| `runs-summary` | `--ledger <账路>` | `{"ledger":…,"summary":{"rows":N,"by_event":{…},"runs":[…]}}` | **只读** | 账路 |
| `runs-append` | `--ledger <账路> --row <整行 json>` | `{"ledger":…,"run_id":…,"event":…}` | **写**（只追加） | 账路 |

既有子命令：`lint`／`close`／`dispatch`／`collect`／`cancel`／`runs`（命令级面；`dispatch` 增 `--backend-policy`，`runs` 增 `--ledger`）。

### 2.1 边界与失败语义

1. **替身后端注入（D2 的落法）**：`--backend-policy` 指到一份后端策略件，其中声明的 kind 就是替身（探活 argv＋会话 argv）。**越闭集即拒派**（后端型不在策略件 `[backend].kinds` 内 → 拒，不静默降级回真后端）；策略件缺件／坏件即拒派（不建场、不冒充）。
2. **`runs-summary` 是纯只读面**：账路缺件即空读（`rows=0`）；账路装载即验有红单时 `status="reject"`。
3. **`runs-append` 是纯写面**：只追加；整行 JSON 的字段闭集照政策件 `[runs].fields` ＋可选字段声明，越型即红；`--row` 非法 JSON 即红。
4. 失败时 `status="reject"` 且退出码非零；不返回空结果冒充成功。

### 2.2 替身后端注入口（D2：进程级）

跨进程边界**不可能**注入 Python 可调用对象 ⇒ 替身＝**后端策略件里声明的 kind**（进程级替身）：

- 替身＝一份后端策略件：其中 `[backend].kinds` 声明的 kind 即替身型，其 `probe`（探活 argv）与 `[backend.spec.<kind>]`（会话 argv）都指到仓内替身可执行件。
- **不许**按函数名注入 Python 回调（跨进程不可能，且那是「通用函数调用口」——设计件 D1 禁）。
- 闭集判据在策略件里（`[backend].kinds`），本件只求值：越闭集即拒派。

## 3. 输入契约

- `--backend-policy`：后端策略件路径（替身后端的声明处）。缺省＝政策件 `[dispatch].backend_source` 登记串（真后端）。
- `--ledger`：运行账路径。缺省＝政策件 `[runs].path` 登记串（经路径源解析）。
- `--row`：整行运行事件 JSON（字段闭集照政策件 `[runs].fields` ＋ `[runs].optional_fields`）。
- 判据一律现读 `core/law/taskbook-policy.toml`（数据件），代码零私设规则。

## 4. 输出契约

- 末行单行 JSON（`tool/op/status/detail/forms_pending`）；人读内容在前。
- 退出码：`0`＝ok；`1`＝红；`2`＝用法错。

## 5. 入口与依赖

- 入口：`py/taskbook.py`（注册表 `taskbook` 行）；只依赖共享底座 `root`（经引导件取仓根与逻辑路径）。
- 依赖声明（`card.toml` 的 `depends_on`）：`root`（shared）。

## 6. 验收契约

- 验收命令（`card.toml` 的 `acceptance_cmd` 唯一执行入口）：`runtime/tests/test_taskbook_openings.py`（八例：替身后端越闭集即拒派／替身策略件缺件即拒派；运行账追行＋读回／汇总面事件分布与每单事件序列／字段闭集越型即红／坏 JSON 即红／缺账路空读／只读面不落件）。
- 设备既有考题面不在本卡验收面内。

## 7. 兼容与变更

- 本设备在 P3 链上的源码位置仍是 `py/taskbook.py`（K-P2 迁移未做）。
- 改输入、输出、退出码、入口、依赖或验收命令时，先改权威规格与 `card.toml`，再改实现与测试。
- 逐子命令契约只住本 SPEC；注册表 `taskbook` 行的 `usage` 只到命令级（不改）。
