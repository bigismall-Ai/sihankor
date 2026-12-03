# REPORT-s1-propsort（S1 prop 种类轨）

> **结论先行：数据行加完了，但“只加一行数据、不改代码”对真实目标不成立。**
> `sorts.toml` 已立第 18 种类 `prop → Prop`，`lean_sketch --all --semantic` 仍是
> **14 本绿、降级 42**（种类数 17→18，旧书不自动改判）；`symbols.py` 绿、词册绿。
> 负例自证真红：`content`／`bool`／普通值传进 `prop` 位全红，`prop` 种类的值传进去绿。
> **但真实谓词 `accept(u)`（`kind=predicate`，返回 `Prop`）传进 `prop` 位仍是红的**——
> 类型推理里 `Ty("prop")` 和内部 `PROP` 是两个名字，数据行接不上。
> 要让 `ebb.record` 的第 4 个实参真正通过，必须在 `py/lean_sketch.py` 加约 2–3 行
> “把 `lean="Prop"` 的原子种类识别成 `PROP`”。按工单硬性“发现必须改代码就停下报”，
> 本轨**没有改代码**，停在这里等裁定。

---

## 一、这事为什么开始

`core/mathematical-model/tide-transaction.toml` 的 TID-04／TID-10 把回执写成
`ebb.record(u, p, consumed(u), accept(u))`。第 4 个实参 `accept(u)` 是一个**命题**
（真或假），而类型语言的“函数实参只能是种类”。`sorts.toml` 里没有“命题”这个种类，
所以这本书一直判不进语义档、只能整册回退旧译法（降级 8 处）。

`REPORT-t5-types.md` §三已点名：`load_sorts／parse_sig_type` 没有“Prop 实参”的写法；
要消掉只能改模型书或改类型语言。S1 轨的设想是照 `bool → Bool` 的先例，
在 `sorts.toml` 加一条 `prop → Prop`，认为 `to_lean` 是数据驱动、加一行就够。
本轨就是来验证这个设想，并守住两条硬边界：不改 `py/lean_sketch.py`、
不改 `signature.toml` 与模型书、降级数必须仍是 42。

## 二、干了什么

1. `core/law/sorts.toml`
   - 原子种类区 `bool` 之后加第 18 种类：
     `name="prop"`、`cn="命题"`、`lean="Prop"`、`params=0`、`ordered=false`、`numeric=false`；
     `meaning` 写明“一个命题（真或假），只能出现在谓词位／命题参数位，不能当普通值来算”。
   - `[registry]` 的 note 从 17 种类改为 18 种类；
   - 头注加一段“第 18 种类 prop 的适用边界”，并写明“本行只立种类，不改任何符号的 type，
     现有 14 本书不因它自动改判（降级数保持 42）”。
2. `core/law/terms.toml`
   - 补词条 `id="prop"`、`cn="命题"`、`aliases=["proposition"]`，
     `definition="一个真或假的说法，只能占谓词位或命题参数位。"`，
     `anchor="公开锚点：命题（proposition），逻辑学与 Lean 4 的 Prop。"`。
3. 负例自证夹具：`experiments/s1-propsort/prop_boundary.py`
   - 走 `lean_sketch` 同一条语义推理路，只换内存夹具（不落盘、不改符号表）；
   - 逐条断言 `content／bool／id → prop` 必须红、`prop` 值 → `prop` 位必须绿，
     并对绿式真的跑一次 Lean。
4. **没有改** `py/lean_sketch.py`、`core/law/signature.toml`、模型书、生成物。

## 三、真实读数

### 3.1 Lean 骨架（验收主命令）

```
env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 py/lean_sketch.py --all --semantic
  语义档：开｜种类 18｜已定类型符号 331｜未定类型符号 247
  [SELFTEST] 通过：坏式三条被杀、好式（∈／⊆／Σ／∪／有界量词）Lean 真接受
  … 14 本逐本 [PASS] …
  共 14 本：绿 14、红 0｜总耗时 3.43s
  … "degraded": 42, "sorts": 18, "typed_symbols": 331
```

加行前基线：种类 17、降级 42；加行后：种类 **18**、降级 **42**（未变动）。

### 3.2 符号门与词册门

```
env PYTHONPATH=py python3 py/symbols.py
{"tool": "symbols", "status": "ok", "detail": {"formulas": 255, "symbols": 536,
 "rows": 578, "missing_in_table": [], "arity_conflict": 0, "problems": []}}
```

```
env PYTHONPATH=py python3 py/terms.py
  词条 137｜断言用词 66/66 在册
{"tool": "terms", "status": "ok", "detail": {"terms": 137, "claim_terms": 66,
 "enrolled": 66, "problems": []}}
```

### 3.3 负例自证

```
env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 experiments/s1-propsort/prop_boundary.py
== 逐条判定 ==
[PASS] content 值 → prop 位            期望 fallback 实得 fallback｜类型对不上 content vs prop
[PASS] bool 值 → prop 位               期望 fallback 实得 fallback｜类型对不上 bool vs prop
[PASS] 普通值(id) → prop 位            期望 fallback 实得 fallback｜类型对不上 id vs prop
[PASS] prop 值 → prop 位               期望 typed    实得 typed
[PASS] 真谓词单独当命题（顶层）        期望 typed    实得 typed
[FAIL] 真谓词 accept(u) → prop 位      期望 typed    实得 fallback｜类型对不上 Prop vs prop
== Lean 真吃一遍（绿式） ==
[PASS] Lean 接受
```

说明：DSL 没有字符串字面量（`tokenize` 只认数字字面量），所以“字符串常量”用
`content` 种类的值 `content_of(u)` 代替——它就是“一段内容”，与字符串常量同类。
这条必须红的负例**真红**；`prop` 种类的值传进去**真绿**，且 Lean 真接受。

### 3.4 总门禁对照

| 时点 | 读数 | 红门 |
|---|---|---|
| 加行前（HEAD 500c912） | 28 道门 25/28 绿 | 证书、聊天口、执法登记 |
| 加行后（本轨） | 28 道门 25/28 绿 | 证书、聊天口、执法登记（同名同数） |

- “证书”基线即红（详因是既有账）；
- “聊天口”红＝`tower_onnx` 模型件不在盘，环境缺件；
- “执法登记”红＝本机门禁台账/候选面既有的陈旧账（候选面里 `py/taskbook.py:1858`
  等旧行号），与 `sorts.toml` 改动无关。
- 本轨没有新增红门。

### 3.5 收口闸 close（`--base master`）

```
python3 py/taskbook.py close --base master
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件
  ✗ 考题实跑绿——没有可跑的考题件名（test_*.py）
  ✗ gates 两趟对照——第二趟比基线多红：证书、真机运行时
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check 绿）
  ✓ commit 信息含批号/规范前缀
── 合计：3/5 项红（close 只核验，不合并）
```

- 前两项红是“没有 `test_*.py` 考题件”——本轨的验收本身（真谓词进 prop 位）
  现在就是红的，不拿一个假绿的考题件充数；与 `REPORT-t5-types.md` 同款处置。
- `证书`红＝本机 mathlib 未装配（`CONV-01／CONV-07` 环境缺件，非证明失败）；
  `聊天口`红＝`tower_onnx` 模型件不在盘；`执法登记`红＝本机门禁台账/候选面旧账。
  这三道在加行前的基线里也在红名单（`证书`在 close 台账基线 d57bb96b 时不在，
  因为那台当时 mathlib 在位；本工作树实测基线即红）。
- `真机运行时`在 close 的连续两趟里偶发红一次；单独连跑两次
  `python3 py/runtime_tests.py` 均为 **46/46 绿**，属环境偶发，不是本轨改动。

## 四、阻塞点：为什么“一行数据”不够

类型推理里的“命题”是内部类型 `PROP = Ty("Prop")`，而 `sorts.toml` 的
`prop` 行被解析成 `Ty("prop")`。`Inferencer.unify` 按**种类名字**合一，
`Ty("prop") ≠ Ty("Prop")`；`parse_sig_type` 给谓词的返回固定是 `PROP`。
于是：

- `holds(accept_prop(u))`（`accept_prop : id → prop`）能绿——两个 `Ty("prop")` 对得上，
  生成的 Lean 是 `holds : Prop → SId`，Lean 真接受；
- `holds(accept(u))`（`accept : id → Prop` 的真实谓词）红——`Prop vs prop` 对不上。
- `accept(u)` 单独当顶层命题是绿的——证明它**确实是命题**，只是接不进 `prop` 参数位。

结论：纯数据行只能造出一个“prop 自己跟自己玩”的孤岛，接不上真实谓词。
`ebb.record` 的第 4 个实参因此**仍然翻不动**；若 `signature.toml` 轨给它填 `prop`，
推理时同样会红。

**最小修法（本轨未改，等授权）**：在 `py/lean_sketch.py` 的
`TypeParser.parse_type` 里，取到 `row` 之后加两行——凡 `params == 0` 且
`row["lean"] == "Prop"` 的原子种类，直接返回内部 `PROP`：

```python
if row["params"] == 0 and row["lean"] == "Prop":
    return PROP
```

这样 `prop` 仍登记在册（文档、词册、种类数都在），但类型推理里它就等于 `Prop`：
真实谓词 `accept(u)` 能进 `prop` 位，`content／bool／id` 照样红。
预计改动 2–3 行、只动 `py/lean_sketch.py` 一处；现有 14 本书没有符号填 `prop`，
降级数应仍是 42（需在改后复跑确认）。

## 五、改了什么／提交

- `core/law/sorts.toml`：加 `prop` 种类＋registry 18＋头注边界。
- `core/law/terms.toml`：加“命题（prop）”词条。
- `experiments/s1-propsort/prop_boundary.py`：负例自证夹具。
- 本报告；`AGENTS.md` 仅机械重渲（新报告入盘，生成物勿手改）。

提交（细粒度，未 merge）：
- `9a81840 feat(law): sorts.toml 立第 18 种类 prop（Lean Prop）`
- `b78a412 feat(law): 词册补命题（prop）词条`
- `65c4b27 docs: s1-propsort 边界自证（一行数据不够接真实谓词）`（报告＋夹具＋AGENTS 重渲）
- 第四笔：本报告补记 close 读数。

## 六、下一步（需要拍板）

1. **请裁定是否授权那 2–3 行代码改**（`py/lean_sketch.py` 的 `parse_type` 把
   `lean="Prop"` 的原子种类识别成 `PROP`）。授权后本轨可续做，负例全绿、
   `ebb.record` 第四参可过、降级数复跑仍应为 42。
2. 若不授权，`prop` 只能作“已登记但暂不投用”的种类；`signature.toml` 轨
   给命题参数位填 `prop` 会红，别填。
3. 若要走“纯数据”路线，唯一能自洽的写法是把所有“返回命题的函数”都改成
   `kind=function, type="… -> prop"`——但它们当顶层命题用时仍会红（`prop vs Prop`），
   所以不推荐；这条已实测，不是猜测。

close 时用 `--base master`；本轨不 merge。
