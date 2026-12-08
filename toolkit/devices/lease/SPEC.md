# lease 设备实现契约（租约工具（工地签还执法面）·P3-B11-OPENINGS 开口面）

> 元数据：`draft@78005f88`；`production_consumer=false`；设备卡：`toolkit/devices/lease/card.toml`。
> 规格回指：`SIH-SPEC-work-orchestration-lease@draft`。
> 本文件描述 `card.toml` 所声明设备的实现契约，**不新增核心规范**，不修改 `core/law/`、数学模型、政策或既有裁定。

## 1. 身份与边界

- 设备：`lease`（租约工具（工地签还执法面））；所有者上下文：`work-orchestration`；阶段：`candidate`。
- 职责：租约签还执法面：现势／续约／正规取消／扫场；**P3-B11-OPENINGS 新增可指定账路的读面／写面与现势推导面**。
- 非目标：不判法、不定政策（判据住 `core/law/lease-policy.toml`）；不管理生产租约账 `core/law/lease.ndjson` 的内容（只读史）；不代 taskbook 派单。

## 2. 开口面（逐子命令契约——注册表 usage 行只到命令级，逐子命令契约住此）

四面（`python3 py/lease.py <子命令> …`）。回执一律末行单行 JSON，信封同其余设备：`{"tool":"lease","status":…,"detail":{…},"forms_pending":[]}`。

| 子命令 | 参数 | 回执（detail 形状） | 只读/写 | 可指定 |
|---|---|---|---|---|
| `read` | `--ledger <账路>`（缺省＝本仓默认租约账）`[--repo <仓根>]` | `{"ledger":…,"rows":N,"events":[{…}],"problems":[…]}` | **只读** | 账路＋仓根 |
| `append` | `--ledger <账路> --row <整行 json>` `[--repo <仓根>]` | `{"ledger":…,"lease_id":…,"event":…}` | **写**（只追加；prev/hash 由本件补） | 账路＋仓根 |
| `derive` | `--ledger <账路>` `[--repo <仓根>]` | `{"ledger":…,"leases":[{"lease_id","state","drift","branch"}],"problems":[…]}` | **只读**（纯函数推导，不写账） | 账路＋仓根 |
| `policy` | 无 | `{"states":{…},"events":{…},"ledger":{…}}` | **只读** | —（现读仓内政策件） |

既有子命令：`status`／`renew`／`cancel`／`sweep`（命令级面；`renew`／`cancel`／`sweep` 增 `--repo` 仓根参数，缺省行为不变）。

### 2.1 边界与失败语义

1. **`read`／`derive` 是纯只读面**：账路缺件即空读（`rows=0`，不造件）；账链被改过时 `problems[]` 带红单并 `status="reject"`（不静默当好账读）。
2. **`append` 是纯写面**：只追加（第二行接第一行的链）；字段闭集越型／事件型越闭集即红（`status="reject"`，退出码 1）；`--row` 非法 JSON 即红。
3. **`policy` 不写任何盘面**（不连库、不落件）。
4. 失败时 `status="reject"` 且退出码非零；不返回空结果冒充成功。

### 2.2 替身后端注入口（D2：进程级）

跨进程边界**不可能**注入 Python 可调用对象 ⇒ 替身＝**账路与仓根本身**：

- 替身账路：`--ledger` 指到临时件即替身租约账（测试面即如此用：不碰生产租约账 `core/law/lease.ndjson`）。
- 替身仓根：`--repo` 指到沙箱仓即替身仓（`derive` 的漂移判读走该仓的 git 通道）。

## 3. 输入契约

- `--ledger`：租约账路径（文件账面）。缺省＝政策件 `[ledger].path` 登记串经路径源解析。
- `--repo`：仓根（漂移判读与租约闸的 git 通道用）。缺省＝本仓。
- `--row`：整行租约账 JSON（字段闭集照政策件 `[ledger].fields` ＋必备键集；越型即拒）。
- 判据一律现读 `core/law/lease-policy.toml`（数据件），代码零私设规则。

## 4. 输出契约

- 末行单行 JSON（`tool/op/status/detail/forms_pending`）；人读内容在前。
- 退出码：`0`＝ok；`1`＝红；`2`＝用法错。

## 5. 入口与依赖

- 入口：`py/lease.py`（注册表 `lease` 行）；只依赖共享底座 `root`（经引导件取仓根与逻辑路径）。
- 依赖声明（`card.toml` 的 `depends_on`）：`root`（shared）。

## 6. 验收契约

- 验收命令（`card.toml` 的 `acceptance_cmd` 唯一执行入口）：`runtime/tests/test_lease_openings.py`（十二例：读面行形／缺账路空读／篡改账带红单；写面行形／链相接／字段闭集越型即红／事件闭集越型即红／坏 JSON 即红；推导面状态＋漂移／只读不落件；政策面闭集＋不落盘）。
- 设备既有用例面不在本卡验收面内。

## 7. 兼容与变更

- 本设备在 P3 链上的源码位置仍是 `py/lease.py`（K-P2 迁移未做）。
- 改输入、输出、退出码、入口、依赖或验收命令时，先改权威规格与 `card.toml`，再改实现与测试。
- 逐子命令契约只住本 SPEC；注册表 `lease` 行的 `usage` 只到命令级（不改）。
