# intake 设备实现契约（入库通道（intake）·P4-B12 开口面）

> 元数据：`draft@78005f88`；`production_consumer=false`；设备卡：`toolkit/devices/intake/card.toml`。
> 规格回指：`SIH-SPEC-model-book-intake@draft`。
> 本文件描述 `card.toml` 所声明设备的实现契约，**不新增核心规范**，不修改 `core/law/`、数学模型、政策或既有裁定。

## 1. 身份与边界

- 设备：`intake`（入库通道（intake））；所有者上下文：`model-book`；阶段：`candidate`。
- 职责：入库通道：把一条新公式从草稿送到「能不能入册」的判定；**P4-B12 新增归属书表读面与草稿干跑读面（只读·不落盘）**。
- 非目标：不判法、不定政策（判据住 `core/mathematical-model/` 与 `core/law/signature.toml`／`terms.toml`）；不写模型书（写回走既有 `--write` 面＋签核包五件套）；不改公理册。

## 2. 开口面（逐子命令契约——注册表 usage 行只到命令级，逐子命令契约住此）

两面（`python3 py/intake.py <子命令> …`）。回执一律末行单行 JSON，信封同其余设备：`{"tool":"intake","status":…,"detail":{…},"forms_pending":[]}`。

| 子命令 | 参数 | 回执（detail 形状） | 只读/写 | 可指定 |
|---|---|---|---|---|
| `book` | 无 | `{"books":{前缀→书册文件},"count":N,"book_files":[书册文件…]}` | **只读** | —（读本仓内登记表） |
| `check` | `--draft <草稿件>` | `{"draft":<件>,"problems":[红单…],"info":{"canon":…,"identity":…}}` | **只读**（干跑，不落盘） | 草稿件 |

既有命令面（原样保留，本卡不改）：`--replay-all`（回放现有模型）、位置参数形 `<draft.toml>`（草稿干跑）、`<draft.toml> --write`（过闸则写回模型书＋断言＋夹具＋签核包五件套）。

### 2.1 边界与失败语义

1. **`book` 是纯只读面**：只吐本仓内的归属书表登记（前缀 → 书册文件），不连库、不落件、不回放模型。
2. **`check` 是纯只读面**：跑的是既有干跑判据（`check_draft`），**与位置参数形的干跑同一套判据**，但**只吐回执、不写任何盘面**（`--write` 的写回能力不在本面）。
3. **`check` 的失败语义分三档**：
   - 草稿缺件／不是合法 TOML → **用法错**（`status="usage"`，退出码 **2**）；
   - 草稿判读有红单（编号前缀无归宿／人话不合规／缺材料断言／缺见证夹具／符号越表／公理指针不存在／推导上游不在册／身份撞车／自由变量换名等价…）→ **拦截**（`status="reject"`，退出码 **1**，`detail.problems[]` 逐条带出）；
   - 全绿 → **过**（`status="ok"`，退出码 **0**，`detail.info.identity` 给身份）。
4. 失败时**不返回空结果冒充成功**：红单必须落在 `detail.problems[]` 里。
5. `book` 多给参数 → 用法错（退出码 2）；`check` 缺 `--draft` 或带不认的参数 → 用法错（退出码 2）。

### 2.2 保留子命令名

`book`／`check` 是**保留子命令名**：位置参数形的草稿干跑请用别的文件名（草稿走 `check --draft <件>` 或位置参数形，二者判据同源）。

### 2.3 替身后端注入口（D2：进程级）

跨进程边界**不可能**注入 Python 可调用对象 ⇒ 替身＝**草稿件本身**：

- 替身草稿：`--draft` 指到临时件即替身草稿（测试面即如此用：不碰仓内任何件）。
- 本设备的两面都不接受仓根／账路参数（判据件都在仓内固定位，改仓根无意义）。

## 3. 输入契约

- `--draft`：草稿件路径（TOML）。缺省＝无（`check` 缺 `--draft` 即用法错）。
- 草稿字段闭集照既有干跑面（`fact_id`／`semantic_label`／`expression`／`gloss`／`axiom_context`／`derived_from`／`claim`／`terms`／`[[case]]`）；判据一律现读 `core/law/signature.toml`（符号表）＋`core/law/terms.toml`（词册）＋`core/mathematical-model/_material/claims.toml`（材料断言）＋模型书，代码零私设规则。

## 4. 输出契约

- 末行单行 JSON（`tool/status/detail/forms_pending`）；人读内容在前（`[RED]` 行）。
- 退出码：`0`＝ok；`1`＝红；`2`＝用法错。

## 5. 入口与依赖

- 入口：`py/intake.py`（注册表 `intake` 行）；只依赖共享底座 `root`（经引导件取仓根与逻辑路径）与 `py/tide_poc.py`（公式登记面）。
- 依赖声明（`card.toml` 的 `depends_on`）：`root`（shared）。

## 6. 验收契约

- 验收命令（`card.toml` 的 `acceptance_cmd` 唯一执行入口）：`runtime/tests/test_intake_openings.py`（十例：book 面正例／多参负例／不落件负例；check 面过闸正例／红单拦截负例／草稿缺件负例／坏 TOML 负例／缺 `--draft` 负例／不认参数负例／不落件负例）。
- 设备既有用例面不在本卡验收面内。

## 7. 兼容与变更

- 本设备在 P3 链上的源码位置仍是 `py/intake.py`（K-P2 迁移未做）。
- 改输入、输出、退出码、入口、依赖或验收命令时，先改权威规格与 `card.toml`，再改实现与测试。
- 逐子命令契约只住本 SPEC；注册表 `intake` 行的 `usage` 只到命令级（不改）。
