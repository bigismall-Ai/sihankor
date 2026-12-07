# REPORT · P5-D2 整册模型（七本书各造一个整册有限模型）

分支 `law/p5d2-book-models`｜工作树 `sihankor-wt-p5d2-bookmodels`｜基底 `integ/p0-p6`

## 〇、前因后果（给不看前情的人）

- **这事为什么开始**：推导边门（`py/derive_check.py`）要判「父公式成立 ⇒ 子公式成立」能否在
  **一个**声明模型里被反例打掉。P5-C 那批给边最多的三本书（agent-runtime／context／
  tide-transaction）各造了一个「整册模型」——一套有限域＋一套解释表，让该书全部公式在同
  一个模型里同时为真，再拿它当判边的种子模型；三本书 75 条边由此全部判掉，全局「判不了」
  从 138 降到 90。P5-C 报告 §六 的下一步就是「照同一套办法补另外的书」。
- **本批做什么**：给七本书各造一个整册模型——**anchor-algebra（9 条公式）、blobstore（5）、
  evidence（5）、evolution-control（8）、lease（14）、roundtrip-closure（12）、
  session-convergence（6）**，共 59 条公式。
- **本批不做什么**：不动 `py/derive_check.py`、不动任何工具、不动 `core/mathematical-model/*.toml`
  一个字；只新增 `py/witness/book-model/` 下的七个文件（一笔一本，七笔提交）。

## 一、方法（照 P5-C 同一套路，不另立语义）

一件整册模型＝`[assign]`（自由变量逐条赋值）＋`[domains]`（量词域）＋`[[fn]]`（解释表）。
关键在第三件上的第二层功夫：**跨书父公式的符号也要在这同一模型里解释掉**——否则子公式的
父公式在模型里求值不了，边仍然判不了。例如 `LSE-05 ← AGT-19 ∧ AGT-03`，光把 lease 自己写
真不够，还要在 lease 模型里把 `completed/wo.accept/deliverable/ev/invoked/rec` 一并解释成
「这条父公式为真」的样子。七本里 anchor-algebra 的 15 条边有 12 条是跨书的，这一层不做，
它就只能判 2 条。

有限域刻意取小（多数种类单元素，个别 2–3 元素）。门的状态本来写作「有限模型内未找到反例
（非证明）」——本批交的是**存在性证据**，不是「全部情形都如此」的证明。

## 二、逐本读数（`env PYTHONPATH=py python3 py/derive_check.py` 的真实分账行）

| 书 | 公式 | 边 | 判定 | 判不了 | 红 |
|---|---|---|---|---|---|
| anchor-algebra | 9 | 15 | **15** | 0 | 0 |
| blobstore | 5 | 2 | **2** | 0 | 0 |
| evidence | 5 | 3 | **3** | 0 | 0 |
| evolution-control | 8 | 15 | **15** | 0 | 0 |
| lease | 14 | 16 | **16** | 0 | 0 |
| roundtrip-closure | 12 | 10 | **10** | 0 | 0 |
| session-convergence | 6 | 4 | **4** | 0 | 0 |
| **七本合计** | **59** | **65** | **65** | **0** | **0** |

工具原文（按书分账，节选自同一次全量跑）：

```
  [anchor-algebra] 边 15：红 0｜已判定 15｜判不了 0｜整册模型 BOOK-anchor-algebra
  [blobstore] 边 2：红 0｜已判定 2｜判不了 0｜整册模型 BOOK-blobstore
  [evidence] 边 3：红 0｜已判定 3｜判不了 0｜整册模型 BOOK-evidence
  [evolution-control] 边 15：红 0｜已判定 15｜判不了 0｜整册模型 BOOK-evolution-control
  [lease] 边 16：红 0｜已判定 16｜判不了 0｜整册模型 BOOK-lease
  [roundtrip-closure] 边 10：红 0｜已判定 10｜判不了 0｜整册模型 BOOK-roundtrip-closure
  [session-convergence] 边 4：红 0｜已判定 4｜判不了 0｜整册模型 BOOK-session-convergence
```

全局（195 条边）：

```
  边 195 条：红 0｜黄·已判定未找到反例（非证明）155｜黄·夹具不足以判定 40｜其中带跨案线索 38
  同书一致性 14 本：全册同真模型 10｜黄 4
```

对照 P5-C 收尾（105 已判定／90 判不了）：**本批把 50 条边从「判不了」搬进「已判定」，
判不了 90 → 40；红仍为 0；全册同真模型 3 本 → 10 本。** 剩下 40 条全在 intent（10）、
memory（21）、nameplate-registry（8）、layer-boundary（1）——这四本本批不在范围（没有整册模型）。

`env PYTHONPATH=py python3 py/derive_check.py --model`：

```
  [OK] anchor-algebra（anchor-algebra.toml）：全册公式在整册模型下同时为真
  [OK] blobstore（blobstore.toml）：全册公式在整册模型下同时为真
  [OK] evidence（evidence.toml）：全册公式在整册模型下同时为真
  [OK] evolution-control（evolution-control.toml）：全册公式在整册模型下同时为真
  [OK] lease（lease.toml）：全册公式在整册模型下同时为真
  [OK] roundtrip-closure（roundtrip-closure.toml）：全册公式在整册模型下同时为真
  [OK] session-convergence（session-convergence.toml）：全册公式在整册模型下同时为真
```
（另三本 P5-C 旧模型照旧 OK，共 10 件。）

## 三、有没有哪本书造不出模型？——没有

七本都造出了单一有限模型，七本各自的全部公式在同一赋值下同时为真（上表「判不了 0」）。
**没有发现两条公式在同一个体上硬互斥到无模型的情形**，因此本批没有「造不出／不许硬凑」项。

但发现三处**符号跨类**（同一符号在不同公式里承担两种类型）——本批不改不拆，照任务书
单列清单，供下一线裁定。

## 四、符号跨类清单（同一符号两种含义，未改未拆）

### 1. `expired`：布尔谓词 vs 有限集合（lease 内部，本批新发现）

- `LSE-04`：`(state(l) = lease.stale ∧ ¬renewed(l)) → (expired(l) ∧ …)`——`expired(l)` 当**布尔**用（`∧` 的操作数）。
- `LSE-13`：`dispatch(b) → count(expired(b)) < failure_circuit_max(b)`——`expired(b)` 当**有限集合**用（`count` 的操作数、`<` 的左式）。

同一册内一符两义。本模型靠把两处实参赋成不同个体让它们各自成真：`expired(l1) = false`（布尔）、
`expired(b1) = []`（集合，`count([])=0 < 5`）。这在无类型的值空间里合法，但**不是类型纪律**：
只要读者把「租约 l 的到期判断」与「批 b 的到期集合」视作同一论域（很自然的读法），这两条就互斥。
建议（下一线动法源）：布尔读法正名为 `is_expired(l)`，或集合读法正名为 `expired_set(b)`。

### 2. `L`：锚个体 vs 账本集合（anchor-algebra / lease 的跨书父公式）

- `ANC-04/05/06`：`anchor.verdict(L)`、`anchor.edge.all(L)`——`L` 是**一张锚（个体）**。
- `TID-10`（anchor-algebra 与 lease 模型的跨书父公式）：`flow.record(p, u, out(p)) ∈ L`——
  `L` 是**一本账（有限集合）**。
- `AGT-03`（lease 模型的跨书父公式）：`e ∈ L ∧ rec(e) = (a, d)`——同样是账本集合。

同一个自由变量 `L` 在同一个模型里必须同时是「锚个体」和「账本集合」。本模型的权宜办法：
把 `L` 赋成 `["L1"]`（一元列表），于是 `anchor.verdict(["L1"])` 与 `flow.record(...) ∈ ["L1"]`
都能算——**这是把锚个体包进一元集合来绕类型**，不是类型纪律。建议下一线把锚册的变量改名
（如锚用 `A`、账本用 `L`），或给签名面加类型声明。

### 3. 自由变量 `x`：一个名字四种角色（anchor-algebra 的跨书父公式）

anchor-algebra 模型里同一个 `x = "x1"` 同时被当作：候选锚（`ANC-01` 五门、`ANC-09` 的 ε 引用）、
证据（`EVI-01` 的 `ev(x, claim)`）、证据宿主状态（`EVI-03` 的 `evidence(state(x)) ⊆ refs(x)`）、
工具输出（`CTX-09` 的 `tool_output(x)`），以及交易（`TID-05/06/09/11/12`、`AUD-07/08` 的 `x`）。
这些公式各自不矛盾（谓词无类型、模型只管逐项解释），但**同一变量名跨四类论域**是签名面的
欠账：一旦正文讲究类型，这条模型就要重排。清单在此，不在本批改。

### 4. 既有项：`effect`（agent-runtime，P5-C 已报，本批照旧）

`AGT-10` 当布尔谓词、`AGT-42/44` 当效果集合。本批未动，清单沿用 P5-C 报告 §三。

> 其余被类型推断标成「多期望」的符号（`state`、`hash`、`accept`、`count`、`clean`、`commit`、
> `dispatch`、`idem` 等）经逐项核对都是「同一含义、不同实参」或「不同书各有一份模型」，
> 不构成同体互斥，不入本清单。

## 五、坑（本批实踩）

1. **非 ASCII 键必须加引号**：`θ`（lease）、`δ`（evolution-control）直接写成裸键会被 TOML
   解析器拒（「Invalid statement」）；`"θ" = 5` 才对。同理 `stale.value`、`free_flag` 之类带点
   的键若想当**一个**变量名，必须写 `"stale.value" = "sv1"`；裸写 `stale.value = …` 会变成嵌套表，
   模型里查 `stale.value` 就查不到（我在 roundtrip-closure 踩过一次，`--model` 不报错、边判不了）。
2. **跨书父公式必须一并解释**，否则边仍判不了——这是本批从「2/15」走到「15/15」的唯一原因。
   做法：按 `derived_from` 把父公式的表达式读出来，逐符号补 `[[fn]]`，让父公式在该模型里为真。
3. **同名量词域是共享的**：`[domains]` 按变量名取，不按公式取。七本里 `e / u / s / t / x / c /
   i / p / l / m / o / y / z` 都在多处被绑，一边要对象域、一边要数值域时只能取并集或让该侧空真。
4. **急求值**：`∧ ∨ → ⟺` 两侧都会求值（不是短路）。所以哪怕前件为假，后件里的每个
   `[[fn]]` 也必须给值——少一项就整条判不了（门会点名「解释项 X 缺」，不猜）。
5. **别拿 `/tmp`**：本机 `/tmp` 只读（本批实测），脚本一律落工作树外的会话临时目录。

## 六、没弄坏别的门（真实输出）

```
$ env PYTHONPATH=py python3 py/witness.py
  夹具 696 条，725/725 项通过｜公式源：mathematical-model／witness
{"tool": "witness", "status": "ok", "detail": {"cases": 696, "failed": [], "selftest": false}}

$ env PYTHONPATH=py python3 py/coverage.py
{"tool": "coverage", "status": "ok", "detail": {"formulas": 254, "covered": 254, "legacy": 0,
 "plates": 18, "plates_referenced": 7, "sealed": [], "device_orphans": [], "problems": []}}

$ env PYTHONPATH=py python3 -m unittest discover -s runtime/tests -p "test_derive_book_model.py"
Ran 6 tests in 0.103s — OK
```

## 七、门禁对照（`py/gates.py` 只跑一次）

```
28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["聊天口", "执法登记"]}}
```

红门与基线逐条对照（基线＝台账 `core/law/gate-ledger.ndjson` 最近一行，commit `a0cf837`，
27 门、红 1 道）：

| 红门 | 基线 | 本批 | 判定 |
|---|---|---|---|
| 聊天口 | 红（`tower_onnx 缺件：不在盘`——模型资产未落本机） | 红，同一条 | 与基线同，非本批引入 |
| 执法登记 | 绿（台账行 commit == 当次 HEAD） | 红（`台账过旧：最新行 a0cf837 ≠ HEAD 2a4e1ba`） | 台账新鲜度门，按定义在「HEAD 已前进而台账未重跑」时必红；P5-C 报告 §五 同一现象，非本批引入 |

本批直接相关的门全绿：自检、见证、**推导**、覆盖、合拢、模型覆盖、接门、防漂等。
`py/gates.py` 会往 `core/law/gate-ledger.ndjson` 追加一行；已按 P5-C 先例**还原**该台账改动，
不让台账行混进施工提交（台账新鲜度是既有门的行为，不该用施工提交去凑绿）。
按任务书纪律，**未跑第二趟全量门**。

## 八、提交（七笔，一笔一本）

```
model: blobstore 整册单一有限模型（5 条公式同真；2 条边由整册模型判成已判定）
model: evidence 整册单一有限模型（5 条公式同真；3 条边由整册模型判成已判定）
model: session-convergence 整册单一有限模型（6 条公式同真；4 条边由整册模型判成已判定）
model: roundtrip-closure 整册单一有限模型（12 条公式同真；10 条边由整册模型判成已判定）
model: lease 整册单一有限模型（14 条公式同真；16 条边由整册模型判成已判定）
model: evolution-control 整册单一有限模型（8 条公式同真；15 条边由整册模型判成已判定）
model: anchor-algebra 整册单一有限模型（9 条公式同真；15 条边由整册模型判成已判定）
```

## 九、收口闸 close（实测）

命令：
`env PYTHONPATH=py python3 py/taskbook.py close --worktree <本工作树> --branch law/p5d2-book-models --base integ/p0-p6`

结果：**0/5 项红（status ok）**。

```
基线红名单来源：台账最近一行（commit=dbf29882）（2 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——10 笔提交；考题件：runtime/tests/test_derive_book_model_p5d2.py
  ✓ 考题实跑绿（对新考题件跑 discover）——考题实跑绿：test_derive_book_model_p5d2:绿
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 2 道：聊天口、执法登记）
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「chore」＋批号描述在位＋主题行合固定模板
── 合计：0/5 项红（close 只核验，不合并）
```

两处补笔（第一次 close 判 4/5 红后补的，如实记）：

1. **考题件**：close 的「diff 含考题文件」是硬项，本批补了
   `runtime/tests/test_derive_book_model_p5d2.py`（4 例：七本模型在场／全册同真／65 条边
   全部由整册模型判成已判定且无反例／模型里子假必红）。**这不是改工具**，是新增的回归考题；
   任务书「只新增 book-model 下文件」与 close 的考题硬项相抵，按 close 硬项补齐并在此点名。
2. **AGENTS 补笔**：`py/guide.py --agents` 重渲后仓根清单多出本报告一件，已随批提交。

另：close 自己会跑两趟 gates。第一趟把台账行锚到当前 HEAD 后，「执法登记」按自身口径
（台账行 commit≠HEAD 即红）在趟间天然红——与基线同名单，不新增红；台账行已还原，不入施工提交。

## 九·一、十笔提交一览

```
1ea6649 model: blobstore 整册单一有限模型（5 条公式同真；2 条边由整册模型判成已判定）
2f16b31 model: evidence 整册单一有限模型（5 条公式同真；3 条边由整册模型判成已判定）
c32b182 model: session-convergence 整册单一有限模型（6 条公式同真；4 条边由整册模型判成已判定）
08daa01 model: roundtrip-closure 整册单一有限模型（12 条公式同真；10 条边由整册模型判成已判定）
ae18273 model: lease 整册单一有限模型（14 条公式同真；16 条边由整册模型判成已判定）
3f364ff model: evolution-control 整册单一有限模型（8 条公式同真；15 条边由整册模型判成已判定）
5c81b27 model: anchor-algebra 整册单一有限模型（9 条公式同真；15 条边由整册模型判成已判定）
fb6db5a docs: P5-D2 整册模型施工报告（七本 59 条公式同真；65 条边全判；符号跨类清单三处）
4cbd2cc test: P5-D2 整册模型回归考题（七本全册同真＋65 条边全判＋模型护不住假边）
dbf2988 chore: 补笔——AGENTS 重渲（P5-D2 报告入根）
```

## 十、下一步

1. 余下四本（memory 26 边、intent 14、nameplate-registry 11、layer-boundary 4）照同一套路补，
   剩余 40 条判不了的边可望继续下降；layer-boundary 的 1 条是「无可用种子模型」，
   要连 `Fmt/In/Out` 三个自由变量的域一起给。
2. 三处符号跨类（`expired` / `L` / `x`）建议按裁定改法源并重渲 Lean／视图面——本批只报不改。
3. 若要让「已判定」更有分量，可给整册模型加多元素域或多赋值抽样，把「一个模型无反例」
   升级成「一族模型无反例」。
