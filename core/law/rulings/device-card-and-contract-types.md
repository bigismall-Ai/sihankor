# 设备卡与契约类型表

签发人：moc（用户 2026-12-13 回复「都行」点头，ZCode 代跑）。

## 一、判定

一句话：**不新造「口型挂载表」——接上现成的设备卡。**旧稿要在仓里另立一张「每型一行、三侧拴住」的表；本件撤掉那个新造口，把这件事落回**已经在跑的那本册**：`toolkit/devices/<设备>/card.toml`（schema `architecture-prep/device-card@2`）＋ `core/law/contract-types.toml`。

三条结论：

- **卡的闭键集就是「行的形制」**：24 键真执行，多一键少一键即整卡不进册（§二）。旧稿「表长什么样」那一节由这一条替掉。
- **契约类型表是「在不在闭集」的唯一判据**：每型一行，`check` 取闭集，`negative` 必须被自己的 check 真的拒（§三）。旧稿「型名全清单／逐条词条／闭集怎么表达」三节（按名字列闭集）整节撤——本件不列名字清单，只立「表里有没有完整一行」。
- **卡对得上代码才进册**：`inputs` 的名集合必须等于入口源码里认得的全部命令行旗标；`acceptance_cmd` 的 `-s` 必须指向本设备自己的非空 tests 目录（§四）。旧稿「未声明→疑似退人」改「未声明＝不同口→放行」。

**撤掉什么（逐节）**：

| 旧稿（`r37tide8-prep/ruling-b-port-type-mount.md`） | 处置 | 为什么 |
|---|---|---|
| §一 主文「照 `sorts.toml` 立一张口型挂载表（工程侧／证据侧／模型侧三侧位）」 | 撤，改「接设备卡」 | 表要新造、要接线、要补 18 张牌；设备卡已在盘、已 84 张、已挂进提交闸 |
| §二 备选并列（表 vs 名单 vs 命名约定） | 撤 | 已被本批的实测淘汰：闭键集＋装载即验已够用 |
| §三 表长什么样（行的形制） | 改成「卡的键集」（§二） | 形制问题不再是开放问题 |
| §四 「18 张牌的补挂载清单」 | 撤（另有册，见 §六） | 牌是铭牌线，卡是设备卡线，两本今天没对齐；本件不替牌补挂载 |
| §五 「逐型的表行草案（14 条）」 | 撤 | 型不是按条列出来的，是按 check 闭集验出来的（§三） |
| §六 「装载与接线怎么算数」 | 保留做法，改成「卡对代码」（§四） | 验的东西对，落点从新表改成卡＋类型表 |

## 二、卡的形制：闭键集真执行

卡是数据件，schema `architecture-prep/device-card@2`，**24 键闭集**（`device_cards.KEYS`）：

```
acceptance_cmd, baseline, card, closed_keys, compat_until, depends_on, device_id,
draft, entrypoints, exit_codes, inputs, lifecycle, notes, outputs, owner_context,
production_consumer, responsibility, schema, sources, spec, spec_id, src, stage, tests
```

读法：

- **多一键、少一键即不进册**（`key_set_problems` 红，进 `[defects]` 单）；`closed_keys = true` 是**声明**，执行靠这一条，不是靠自觉。
- **三格各有出处**：`In(d)` 取 `inputs` 里 `required=true` 的 `contract`；`Out(d)` 取 `outputs` 里 `kind≠exit-code` 的 `(kind, contract)`；`Acc(d)` 取 `tests` 指向目录的全部文件（名＋内容哈希）。名字、说明、出处、实现路径都不进这三格。
- **卡在盘就在册的候选**：有卡不等于进册——还要过键集、契约名可解、对得上代码、验收算得出四关（§四）。
- **无验收面／无入口的卡照实留痕**：进不了册的写进 `[defects]` 基线（原因原句），不假装它进册。

## 三、契约类型表：`core/law/contract-types.toml`

每型一行：`id`／`cn`／`side`／`payload`／`check`／`negative`。

- `check` 取闭集：`flag`／`str`／`str-nonempty`／`int`／`float`／`enum`／`path-existing`／`path-new`／`path-key`／`git-rev`／`json-envelope`。
- **装载即验，任一行不合格即整表拒载**：`id` 重名、`check` 不在闭集、`enum` 没有 `values`、`negative` 空、`negative` **竟然通过了它自己的 check**（判据没牙）。
- **现 11 型，只许追加**，不许改写已有 id 的语义（改写＝换型，等于换了身份，须走裁定）。
- **卡上的契约名必须在表里有一行**：查不到即这张卡进不了册（不是「疑似」，是没挂载）。

这条替代旧稿「型名全清单＋逐条词条＋闭集怎么表达」三节：**闭集靠数据件的键面装载即验，不靠代码里的名单**——这正是 `core/law/sorts.toml` 的老样子。

## 四、卡对得上代码（必读面）

进册的硬条件之一：

1. **输入名集合＝代码旗标集合**：卡上 `kind=cli-flag` 的输入名（去掉 `--`）必须**等于**入口源码里认得的全部命令行旗标；卡上多了、少了都红。
2. **代码旗标怎么取**：本仓设备**没有一个**用 argparse，全是手写 argv 解析。故按五条机械规则从入口源码 AST 取（同一套规则对所有设备，不按设备私设）：① `add_argument` 首参；② 名字含 flag／arg_value／option／take_option／opt／arg 的取位函数的 `'--x'` 实参；③ 字典字面量的 `'--x'` 键；④ 与 `'--x'` 的 `==` 比较；⑤ 容器名含 arg／opt 的 `'--x' in 容器`；另 `startswith('--x')` 计入。帮助旗（`-h`／`--help`）不计契约输入。
3. **`entrypoints` 与 `sources` 的 path 必须在树里**（不在树里即红——卡与盘对不上）。
4. **`acceptance_cmd` 的 `-s` 必须指向本设备自己的 tests 目录（或其子目录）且非空**；`-p` 可有可无，但**不带 `-p` 时必须盖住整目录**——否则「验收面只盖一部分」会让 `Acc` 算出来的身份偏小（本批把 plate-map 自己的 `-p` 去掉了，正是为此）。

## 五、起草器（只从代码与登记册取，不私设）

- `python3 sih plate-map --draft <设备名>`：一件草稿走 stdout（不落盘）。
- `python3 sih plate-map --draft-all <输出目录>`：全量草稿落仓外目录（**不许写进仓**）。
- 起草规则（`src/card_draft.py` 头注）：键集直接引用闭集；契约按三条机械规则定（输出位→`cli-path-out@1`、输入位→`cli-path-in@1`、其余→`cli-switch@1`）；旗标一律 `required=false`；`sources` 只收入口文件；`tests` 记在卡的 `tests` 键。
- **起草器只生成待签草稿**：它不从散文猜口型、不替设备定身份；草稿要不要留、`required` 要不要改、契约标法要不要统一，都是人的事（起草器标 `stage="candidate"`）。

## 六、两本册、三本登记册：粒度如实写

- **两本册今天没对齐**：`core/law/device-plates.toml` **18 张牌**（铭牌线：`sig`／`spec`／`impl`／`prov`）；`toolkit/devices/*/card.toml` **84 张卡**（设备卡线：三格身份）。牌上 0 张有机械口字段，卡上的 In／Out 也不来自牌。**对齐留后续**——本件只声明：身份用卡，不用牌；牌的挂载是另一条线。
- **三本登记册粒度不同**：设备目录 **84**（`toolkit/devices/` 下的子目录）、设备登记册 **72**（`toolkit/registry.toml` 的 `devices`）、命令行册 **78**（`core/law/cli-registry.toml` 的 `[[cli]]`）。三个数不相等不是错——目录里有库件与无命令行入口的件，登记册与命令行册各有自己的收录口径。判重门走的是**目录**（84），所以三个人口别混着数。

## 七、限度

- **卡对得上代码只到「旗标名集合」**：旗标**语义**（这个 `--x` 取的是路径还是整数）不进检查；卡把 `--x` 标成 `cli-text@1`、代码其实当路径用，机器不红。这是已知边界，靠补卡时统一标法。
- **`touches` 不验语义**：同口家族用的「碰到的位置」只认位置串与键名，两件位置面相同、语义不同仍同族（族只作读数，不判红）。
- **40 台进不了册的判不了**（无验收面 28、无入口 16、兼有 4）：卡在盘但不进册，不参与判重。
- **起草器不猜口型**：它给的契约是机械默认（`cli-switch@1` / `cli-path-in@1` / `cli-path-out@1`），设备真挂什么口要人核；今天 84 张卡里绝大多数是这套默认，正是「身份能算但语义不细」的地方。
- **本件不改任何法源件、不动 18 张牌、不动 `toolkit/registry.toml`**；只把「口型怎么挂」这件事指回设备卡与契约类型表。

来源：用户 2026-12-12 方向一（按挂载判，不按名字判）与方向二（不存在疑似→退人）；ZCode 裁 R541／R546；已建成并验过＝`toolkit/devices/plate-map/card.toml`、`src/device_cards.py`（闭键集／类型表装载即验／代码旗标五规则／验收目录检查）、`src/card_draft.py`（起草器）、`data/card-baseline.toml`（棘轮）、`python3 sih plate-map --cards` 读数 84／84／44／40；只读核对＝`core/law/contract-types.toml`（11 型）／`core/law/device-plates.toml`（18 张）／`toolkit/registry.toml`（72）／`core/law/cli-registry.toml`（78）／`core/law/sorts.toml`（闭集装载即验的老样子）／`r37tide8-prep/ruling-b-port-type-mount.md`（被撤的旧稿）。

