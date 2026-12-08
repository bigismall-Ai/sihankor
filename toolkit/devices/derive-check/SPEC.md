# derive-check 设备实现契约（推导边反例搜索（derive-check）·P4-B12 开口面）

> 元数据：`draft@78005f88`；`production_consumer=false`；设备卡：`toolkit/devices/derive-check/card.toml`。
> 规格回指：`SIH-SPEC-model-book-derive-check@draft`。
> 本文件描述 `card.toml` 所声明设备的实现契约，**不新增核心规范**，不修改 `core/law/`、数学模型、政策或既有裁定。

## 1. 身份与边界

- 设备：`derive-check`（推导边反例搜索（derive-check））；所有者上下文：`model-book`；阶段：`candidate`。
- 职责：推导边反例搜索：拿见证夹具的有限模型搜「父真∧子假」，另核同书能否同时满足；**P4-B12 新增四张只读面（册清单／边清单／整册一致性／种子 case）**。
- 非目标：不判法、不定政策（判据＝模型书＋见证夹具＋整册模型三处现读，代码零私设语义）；不另立求值语义（求值原语与见证门同口径）；不改模型书、不改夹具。

## 2. 开口面（逐子命令契约——注册表 usage 行只到命令级，逐子命令契约住此）

四面（`python3 py/derive_check.py <子命令> [--参数]`）。回执一律末行单行 JSON，信封同其余设备：`{"tool":"derive-check","status":…,"detail":{…},"forms_pending":[]}`。

| 子命令 | 参数 | 回执（detail 形状） | 只读/写 | 可指定 |
|---|---|---|---|---|
| `books` | 无 | `{"books":[册名…],"count":N,"facts":N,"cases":N,"facts_per_book":{册名→条数},"book_models":[整册模型册名…]}` | **只读** | —（读仓内模型书／夹具） |
| `edges` | 无 | `{"edges":[{"child":…,"parent":…}…],"count":N,"dangling":[父号…]}` | **只读** | — |
| `book` | `--book <册名>` | `{"book":册名,"facts":N,"verdict":"ok｜yellow","formulas":N,"rows":N,"truncated":bool,"model":…,"model_file":…,"reason":…,"false_formulas":[…],"undecided_formulas":[…],"missing":[…]}` | **只读** | 册名 |
| `case` | `--book <册名> --fact <公式号>` | `{"book":册名,"fact":公式号,"case":{种子 case}}` | **只读** | 册名＋公式号 |

既有旗标面（原样保留，本卡不改）：无参（全量：全部推导边＋同书一致性）、`--list`、`--edge <子公式号>`、`--selftest`、`--loose`、`--model`。

### 2.1 派发口径

开口子命令**先于**旗标面判：`argv[0]` 落在 `books`／`edges`／`book`／`case` 四名之一即走开口面；其余一律走既有旗标面（行为一字不变）。

### 2.2 边界与失败语义

1. **四面都是纯只读面**：不写模型书、不写夹具、不落任何盘面（跑完盘面无新件）。
2. **读不了即红**（`status="reject"`，退出码 **1**，fail-closed）：模型书／夹具／整册模型装载失败（坏 TOML／整册模型缺 `[model].book`／`kind` 不对／同键多值／缺 name·value／量词域不是有限集合／模型书零条公式）。**不猜默认值、不跳过。**
3. **用法错**（退出码 **2**）：`book` 缺 `--book`／册名不在册／该册零在册公式；`case` 缺 `--book` 或 `--fact`／整册模型不在场／公式不在册；`books`／`edges` 多给参数。
4. **判读口径与门禁面同源**：同书一致性只出「绿（ok）／黄（有限模型内未找到反例·非证明）」；**红只来自「同一个声明模型里确定的父真∧子假」**——本面不判红，故判读类结果一律退 0（黄不冒充绿，也不冒充红）。
5. 失败时**不返回空结果冒充成功**：判读结果必带 `verdict` 与 `reason`。

### 2.3 替身后端注入口（D2：进程级）

跨进程边界**不可能**注入 Python 可调用对象 ⇒ 替身＝**判读面读的源件本身**：

- 本设备的三处源件（模型书 `core/mathematical-model/`、见证夹具 `py/witness/`、整册模型 `py/witness/book-model/`）都在仓内固定位，本轮开口**不接受仓根参数**（判据源不可替换——可替换的是公式内容本身，而那由法源批管）。
- 调用方要替身模型时，走仓根替身树（沙箱仓）；本设备只读仓内源件，不写。

## 3. 输入契约

- `--book`：模型书名（须是模型书里在册的册名）。
- `--fact`：公式号（须在模型书里在册）。
- 判据一律现读三处源件（模型书／见证夹具／整册模型），代码零私设规则。

## 4. 输出契约

- 末行单行 JSON（`tool/status/detail/forms_pending`）；人读内容在前。
- 退出码：`0`＝ok（含黄）；`1`＝红；`2`＝用法错。

## 5. 入口与依赖

- 入口：`py/derive_check.py`（注册表 `derive-check` 行；门「推导」引本件）；只依赖共享底座 `root`（经引导件取仓根与逻辑路径）＋同仓求值原语（`py/tide_poc.py` 的 tokenizer／Parser、`py/witness.py` 的有限模型原语）。
- 依赖声明（`card.toml` 的 `depends_on`）：`root`（shared）。

## 6. 验收契约

- 验收命令（`card.toml` 的 `acceptance_cmd` 唯一执行入口）：`runtime/tests/test_derive_check_openings.py`（十二例：books 面正例／多参负例；edges 面正例／多参负例；book 面正例／册名不在册负例／缺参负例；case 面正例／公式不在册负例／册名不在册负例／缺参负例；四面跑完盘面无新件）。
- 设备既有用例面不在本卡验收面内。

## 7. 兼容与变更

- 本设备在 P3 链上的源码位置仍是 `py/derive_check.py`（K-P2 迁移未做）。
- 改输入、输出、退出码、入口、依赖或验收命令时，先改权威规格与 `card.toml`，再改实现与测试。
- 逐子命令契约只住本 SPEC；注册表 `derive-check` 行的 `usage` 只到命令级（不改）。
