# 小模型显式状态穷举检验器（model-check）

> 阶段：candidate（本单新建；只建检验器并验一台模型，不碰被验代码本体）。
> 本件不是法源。判据只求值，不私设任何具体模型的规则——模型写在模型件里，检验器只负责穷举与报最短路径。

## 1. 身份与边界

- 设备：`model-check`；所有者上下文：`toolkit`；入口：`src/model_check.py`（`main`）。
- 职责：拿一份**模型声明**（状态变量、动作、规则、界），从初始状态按动作展开到界内全部可达状态，
  每状态判规则；发现违反即记录**最短路径**（状态序列＋每步动作名）。
- 能吃什么：任何按本件第 3 节形制写的模型——不认「硬编码闸」这个词，也不含任何闸专用分支。
- 非目标：不取代 TLC（引擎层不移植，ZCode R433）；不改被验代码；不写账；不联网；不装 Java。

## 2. 用法

```
python3 sih model-check --model <模型件> --out <输出目录> [--arm <臂名>] \
                        [--max-depth N] [--max-states N]
```

- `--model`：模型件（一个 Python 文件，见第 3 节）。
- `--out`：输出目录（不存在则建）。写 `state-graph.mmd`（Mermaid 状态图）与 `report.md`（文字报告）。
- `--arm`：模型件暴露 `MODELS` 时按名选臂（多臂件必须给）；单臂件（只暴露 `MODEL`）可省。
- `--max-depth`／`--max-states`：覆盖模型自报的界（不给就用模型 `bound`）。

退出码：`0`＝界内无违反；`1`＝有违反（报告里给最短路径）；`2`＝用法／装载／形制错。
stdout 末行单行 JSON：`{"tool","status","detail","forms_pending"}`，`status` ∈ `ok`／`violation`／`reject`／`usage`。

## 3. 模型形制

模型件是一个普通 Python 文件，暴露 `MODEL`（一个字典）或 `MODELS`（臂名→字典）。字典键：

| 键 | 必填 | 说明 |
|---|---|---|
| `name` | 是 | 模型名（进报告标题与 JSON detail） |
| `vars` | 是 | `{变量名: 值域元组}`；值域元组只用于出图与自检，穷举靠动作生成 |
| `init` | 是 | 初始状态：`{变量名: 值}` |
| `actions` | 是 | 动作列表：`{"name", "params", "enabled"?, "effect"}` |
| `invariants` | 是 | 规则列表：`{"name", "holds", "why"?}`；`holds(state)->bool` |
| `bound` | 否 | `{"max_depth": 6, "max_states": 200000}` |
| `label` | 否 | `state->str`：把状态写成读者能看懂的话（出图与报告用）；缺省按变量逐项印 |
| `violation_kind` | 否 | `state->str`：违反形（同一规则的不同坏法分开列，各给最短路径） |
| `rule_refs` | 否 | `[{"rule","where","behaviour"}]`：模型规则↔被验代码对照表（进报告） |
| `note` | 否 | 一句话说明（进报告开头） |

动作：`params` 是 `[(参数名, 取值元组)]`，穷举时做笛卡尔积；`enabled(state, args)` 缺省恒真；
`effect(state, args)` 返回新状态（返回 `None`＝不产生转移）。状态值必须是可哈希的（映射亦可，内部会冻成有序元组）。

**约定（模型作者自己守）**：状态一变，上一次的判语就作废——动作里要把「判」字段清成中性值，
只有「判」动作能写结果。这样「判」永远是对当前这棵树算出来的，不会出现拿着旧判语说事。

## 4. 穷举与最短路径

BFS 逐层展开：先入队的深度更浅，因此**首次发现的违反状态，其路径就是最短路径**。
报告对每条被违反的规则给状态序列与每步动作名；带 `violation_kind` 的模型按违反形分组，
每种形各给一条最短路径（本单要的两条反例就是这样各自成形的）。
出图：界内可达状态 ≤ 80 个时全量画；超过则只画违反路径上的状态（全量读数在 `report.md` 首部）。

## 5. 被验模型：硬编码闸判定逻辑

模型件：`models/hardcoding_gate.py`。状态＝每件每类条数（`known`＋`alien`）、基线条数（`base`）、
基线是否被改（`updated`）、是否已签（`signed`）、判语（`verdict`）；起始树＝基线那一版。
动作：`AddHit`／`ReplaceHit`（同数替换）／`DeleteHit`（删行不罚）／`UpdateBaselineUnsigned`／
`UpdateBaselineSigned`／`GuardRun`。界：2 件 × 1 类、条数上界 2、深度 5。

规则两条：① 判 pass 时不许有新硬编码；② 判 reject 时必须真有新硬编码（不许误红）。

| 模型规则 | 落到 `hardcoding_guard` 哪一处 | 代码里的实际行为 |
|---|---|---|
| 条数涨才红 | `compare_trees`：`file_growth` 只在 `n > o` 时记 | 条数持平（同数替换）不进 growth，闸不红 |
| 新件有命中即红 | `compare_trees`：`new_file_hits` | 旧侧树成员集里没有的件，任何命中都红 |
| 删行不罚 | `compare_trees`：只收 `n > o` | `n < o` 不入 growth |
| 基线更新只填理由 | `write_baseline`：棘轮／新债／逐件只降不涨三闸，另只要 `reason` | 无签核栏、无签核校验 |
| 基线更新须已签 | 保险臂新增（现行码里没有） | 现行码只收 `--reason` |

两臂同状态机、同规则，只在「判」那一步不同：

- `toothed`＝现行闸：只看条数涨与新件命中 → 界内两条反例（同数替换、基线自更新未签），各 2 步／3 步。
- `insurance`＝改后闸：同数替换也拦、基线更新须已签 → 同一界内无反例。

## 6. 验牙（坏变体）

`models/hardcoding_gate.py` 另带四台把「判」故意改坏的臂，检验器对每一台都必须报出违反：

| 臂 | 坏在哪 | 逮住的反例形 |
|---|---|---|
| `bad-same-count` | 删掉「混进基线外串」那条检查 | 同数替换 |
| `bad-unsigned` | 删掉「基线更新须已签」那条检查 | 基线自更新未签 |
| `bad-new-file` | 删掉「新件有命中即红」那条检查 | 新件有命中 |
| `bad-delete-growth` | 把「n>o 才算涨」改成「条数与基线不等就算涨」 | 误红（没有新硬编码却判红） |

摆不出反例＝检验器没牙（本单判失败，实话报）。自测逐个钉住（`tests/test_model_check.py` 的 `Mutants` 类）。

## 7. 自测

```
env PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=<本设备 src 目录>:<本设备 models 目录> \
    python3 -m unittest discover -s <本设备 tests 目录> -p test_model_check.py -v
```

覆盖：两臂读数（两条反例形／保险臂无反例）、最短性与端点合法性、四条坏变体逐个被逮、
界截断、与硬编码闸无关的通用小模型、入口退出码与末行 JSON、形制校验、对照表覆盖三处代码面。

## 8. 已知边界

- 只看界内的可达状态（有界穷举，非归纳证明）：界给多大，结论就只覆盖多大。
- 状态值须可哈希；动作是纯函数（不许动外部状态）。
- 不判模型本身写得对不对（那是人对表的事，本件只把「模型说什么」机械跑出来）。
