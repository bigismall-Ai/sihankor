# lesion 设备实现契约（病灶台账（lesion）·P4-B12 开口面）

> 元数据：`draft@78005f88`；`production_consumer=false`；设备卡：`toolkit/devices/lesion/card.toml`。
> 规格回指：`SIH-SPEC-records-lesion@draft`。
> 本文件描述 `card.toml` 所声明设备的实现契约，**不新增核心规范**，不修改 `core/law/`、数学模型、政策或既有裁定。

## 1. 身份与边界

- 设备：`lesion`（病灶台账（lesion））；所有者上下文：`records`；阶段：`candidate`。
- 职责：病灶台账：病灶源闭集五路＋状态机＋聚合索引纪律；人报一手记录口＋机器四路现算聚合；**P4-B12 新增政策读面／机器路读面／人报路读面（三面·只读）**。
- 非目标：不判法、不定政策（判据住 `core/law/lesion-policy.toml`，代码零私设规则）；不代写传感器路（自动写入归轮 3 触发器）；不管理生产病灶账 `core/law/lesions.ndjson` 的内容（只读史）。

## 2. 开口面（逐子命令契约——注册表 usage 行只到命令级，逐子命令契约住此）

三面（`python3 py/lesion.py <子命令> [--root <仓根>]`）。回执一律末行单行 JSON，信封同其余设备：`{"tool":"lesion","status":…,"detail":{…},"forms_pending":[]}`。

| 子命令 | 参数 | 回执（detail 形状） | 只读/写 | 可指定 |
|---|---|---|---|---|
| `policy` | `[--root <仓根>]` | `{"policy":{政策件全文}}` | **只读** | 仓根 |
| `machine` | `[--root <仓根>]` | `{"count":N,"lesions":[{id,source,evidence_ref,found_at,state,note}…]}` | **只读**（读源件现算，不落账） | 仓根 |
| `human` | `[--root <仓根>]` | `{"ledger":<件>,"count":N,"lesions":[{id,source,evidence_ref,found_at,state,note}…]}` | **只读**（从账单遍推导，不落账） | 仓根 |

既有子命令（原样保留，本卡不改）：`report <source> --evidence <ref> [--note <t>]`（**写**·人报一手记录）、`list [--state <s>]`（合并聚合读面）、`mark <id> --state <s>`（**写**·状态转移）、`--selftest`（负例自证）。

### 2.1 三面与既有 `list` 面的差别

- `list` 是**合并聚合面**：机器四路现算＋人报账派生合并后给（可按态过滤）。
- `machine` 只给**机器路**（`model-coverage-yellow`／`registry-broken`／`autopsy-finding`／`mutation-red` 四路现算），**不含人报账**。
- `human` 只给**人报路**（从事件账单遍推导的现势），**不含机器路**。
- 两类不互拷（台账是索引不是拷贝）：机器路现读源件，人报行是台账的一手行。

### 2.2 边界与失败语义

1. **三面都是纯只读面**：不连库、不落件、不回放；机器路现读源件，人报路现读账。
2. **`policy` 的失败语义**：政策件缺件／坏 TOML／缺段／越闭集 → **红**（`status="reject"`，退出码 **1**，fail-closed，不猜默认值）。
3. **`human` 的失败语义**：账装载有红单（字段闭集越型／事件越闭集／源越闭集／状态越闭集）**或**账链验红（prev 链断／hash 对不上）→ **红**（退出码 **1**，`detail.problems[]` 逐条带出）；**不退半截结果**。
4. **`machine` 的失败语义**：源件不在场／源件坏件即跳过该条（沿用既有聚合纪律），不因此红；政策件本身坏则红（见 2）。
5. 三面多给参数 → 用法错（退出码 2）。

### 2.3 替身后端注入口（D2：进程级）

跨进程边界**不可能**注入 Python 可调用对象 ⇒ 替身＝**仓根本身**：

- 替身仓根：`--root` 指到沙箱仓即替身仓（测试面即如此用：真政策件照抄＋夹具源件，不碰仓内主检出）。
- 病灶账是仓内件（政策件 `[ledger].path` 登记串经路径源解析），随 `--root` 一同指向替身仓。

## 3. 输入契约

- `--root`：仓根（政策件与病灶账的定位根）。缺省＝本仓。
- 判据一律现读 `core/law/lesion-policy.toml`（数据件）：源闭集、条目字段闭集、状态机、聚合纪律、接线、账字段闭集。

## 4. 输出契约

- 末行单行 JSON（`tool/status/detail/forms_pending`）；人读内容在前。
- 退出码：`0`＝ok；`1`＝红；`2`＝用法错。

## 5. 入口与依赖

- 入口：`py/lesion.py`（注册表 `lesion` 行）；只依赖共享底座 `root`（经引导件取仓根与逻辑路径）。
- 依赖声明（`card.toml` 的 `depends_on`）：`root`（shared）。

## 6. 验收契约

- 验收命令（`card.toml` 的 `acceptance_cmd` 唯一执行入口）：`runtime/tests/test_lesion_openings.py`（十例：policy 面正例／多参负例／政策件缺件 fail-closed 负例；machine 面正例／索引非拷贝负例／不落件负例；human 面正例／账行越闭集负例／多参负例／不落件负例）。
- 设备既有用例面不在本卡验收面内。

## 7. 兼容与变更

- 本设备在 P3 链上的源码位置仍是 `py/lesion.py`（K-P2 迁移未做；`core/paths.toml` 键 `lesion_src` 的 target 是 `toolkit/devices/lesion/src/lesion.py`）。
- 改输入、输出、退出码、入口、依赖或验收命令时，先改权威规格与 `card.toml`，再改实现与测试。
- 逐子命令契约只住本 SPEC；注册表 `lesion` 行的 `usage` 只到命令级（不改）。
