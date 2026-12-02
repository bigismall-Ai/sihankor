# REPORT · P5-D1 整册模型（intent／layer-boundary／memory／nameplate-registry）

分支 `law/p5d1-book-models`｜工作树 `sihankor-wt-p5d1-bookmodels`｜基底 `integ/p0-p6`

## 〇、前因后果（给不看前情的人）

- **这事为什么开始**：P5-C 给边最多的三本书（agent-runtime／context／tide-transaction）各造了一个
  「整册有限模型」，让 75 条推导边从「判不了」变成「已判定」。仍剩 11 本书、90 条边判不了，
  根因是见证夹具按「一条公式一摊场景」组织，父公式的变量不在子的场景里，求值时缺域／解释项多值。
- **本线做什么**：照同一套办法，给 **intent（27 条公式）、layer-boundary（25 条）、
  memory（15 条）、nameplate-registry（18 条）** 各造一个整册模型——一套有限域＋一套解释表，
  使该书全部公式在同一个模型里同时为真，落成 `py/witness/book-model/<书>.toml`。
- **本线不做什么**：不改 `py/derive_check.py`、不改任何工具、不改 `core/mathematical-model/*.toml`
  一个字；不为让模型成立去改条文或改名。

## 一、做了什么（四本书，四笔提交）

| 书 | 模型文件 | 本册公式 | 为判边一并做真的跨书父公式 |
|---|---|---|---|
| nameplate-registry | `py/witness/book-model/nameplate-registry.toml` | 18/18 真 | 无（11 条边全在本册内） |
| layer-boundary | `py/witness/book-model/layer-boundary.toml` | 25/25 真 | THM-04 |
| memory | `py/witness/book-model/memory.toml` | 15/15 真 | AGT-16、AGT-20、AGT-11、AGT-03、CTX-12、CTX-04、CTX-02、CTX-14、CTX-23、ANC-04、ANC-08、INT-07 |
| intent | `py/witness/book-model/intent.toml` | 27/27 真 | GRA-02 |

模型世界观（人话，各件文件头也写了）：

- **nameplate-registry**：两张铭牌 i1／j2 同口异规格——sp1 未过解析（`canon(sp1)=nil`）、sp2 能解析，
  于是「同口不同规格合法共存、判不了重先当疑似、疑似退人」三条同时成立；r1 在册，e1 入目录但没过闸。
- **layer-boundary**：一件同形幂等表示件（`In=Out`、投影与归一都幂等、不是换形件）；一台只引用
  基础件的设备；一个计划／参数／验收三件齐的组件；组件内一条表示性连线；实现图无活边。
- **memory**：审计用途记忆永记（`not_evictable`）、校准集限容、教训已提案并签发落盘、隔离件由
  可信方转正后进活跃面；上下文一轮装配不超预算；账本只读。
- **intent**：单意图 iA／单状态 s1 的最小概率世界——先验 1、发射 1、归一 1、更新 1、跳变后仍 1；
  失配尺与回退尺都是 `log(1/1)=0`；另一意图 iB 与 iA 轨迹相同、包线互罩；假设 h1 的 κ=1/2，
  立/改/迁三笔都在册且重放读回同一个 κ 与状态。

## 二、验收读数（`env PYTHONPATH=py python3 py/derive_check.py`，退出码 0）

**结论：四本全部造得出模型，没有一本「无模型」；四本合计 55 条边全部判掉、红 0。**

| 书 | 边数 | 改前 已判定／判不了 | 改后 已判定／判不了 | 红 |
|---|---|---|---|---|
| intent | 14 | 4 / 10 | **14 / 0** | 0 |
| layer-boundary | 4 | 3 / 1 | **4 / 0** | 0 |
| memory | 26 | 5 / 21 | **26 / 0** | 0 |
| nameplate-registry | 11 | 3 / 8 | **11 / 0** | 0 |
| **四本合计** | **55** | **15 / 40** | **55 / 0** | **0** |

全局（本分支实测）：

```
  边 195 条：红 0｜黄·已判定未找到反例（非证明）145｜黄·夹具不足以判定 50｜其中带跨案线索 38
  [intent] 边 14：红 0｜已判定 14｜判不了 0｜整册模型 BOOK-intent
  [layer-boundary] 边 4：红 0｜已判定 4｜判不了 0｜整册模型 BOOK-layer-boundary
  [memory] 边 26：红 0｜已判定 26｜判不了 0｜整册模型 BOOK-memory
  [nameplate-registry] 边 11：红 0｜已判定 11｜判不了 0｜整册模型 BOOK-nameplate-registry
  同书一致性 14 本：全册同真模型 7｜黄 7
```

（改前全局是 105 已判定／90 判不了；本批新增 40 条已判定，与四本逐项相加吻合。）

`py/derive_check.py --model` 逐本复算（不是声明）：

```
  [OK] agent-runtime（agent-runtime.toml）：全册公式在整册模型下同时为真
  [OK] context（context.toml）：全册公式在整册模型下同时为真
  [OK] intent（intent.toml）：全册公式在整册模型下同时为真
  [OK] layer-boundary（layer-boundary.toml）：全册公式在整册模型下同时为真
  [OK] memory（memory.toml）：全册公式在整册模型下同时为真
  [OK] nameplate-registry（nameplate-registry.toml）：全册公式在整册模型下同时为真
  [OK] tide-transaction（tide-transaction.toml）：全册公式在整册模型下同时为真
```

另跑两道相关门，均绿：

```
witness：夹具 696 条，725/725 项通过（status ok，exit 0）
coverage：公式 254 覆盖 254、铭牌 18（孤儿 0）、problems []（status ok，exit 0）
```

## 三、符号跨类清单（重点：没有偷改条文，全部如实点名）

机械扫描（四本书＋全部跨书父公式，按求值位置分「数值／集合／布尔」三类上下文）只查出一处
**硬类型冲突**；另有两处「同符号两种读法」（数值位 vs 个体位）与一处元语言重载。逐条列：

### 1. `L` —— **硬冲突：数值上限 vs 账本集合**（memory ← 跨书 tide-transaction）

- 数值读法：`MEM-04`（memory.toml）`… ∧ len_each(injected) ≤ L ∧ …`——`≤` 的操作数必须是数。
- 集合读法：`AGT-03`（agent-runtime.toml）`invoked(a,d) → ∃ e . e ∈ L ∧ rec(e) = (a,d)`——
  `∈` 右式必须是有限集合。
- 触发证据（同一赋值下无解）：

  ```
  把 L 赋成集合 ["r1"]：MEM-04 => EvalError: ≤ 右式 不是有理数：['r1']
  把 L 赋成数值 800、量词域 e 非空 ["e2"]：AGT-03 => EvalError: ∈ 右式 不是有限集合：800
  ```

- **本模型怎么成立的（如实交代）**：L=800（数值），并把 `[domains] e = []` 置空——`AGT-03` 的
  存在量词在空域上为假，`e ∈ L` 这一支根本不被求值；`AGT-20` 的 `refs(L)`、`ANC-04` 的
  `anchor.verdict(L)` 都把 L 当不透明实参（函数参数不做类型约束），所以能过。
  这是**「让集合读法的那一支空转」**，不是把两种读法调和了：只要 e 域非空，同一模型立刻
  在 MEM-04 或 AGT-03 上报错。按类型纪律读，这两条互斥。
- 建议（下一线，不在本批动法源）：把账本正名为 `ledger`（或把长度上限正名为 `L_max`），
  二者选一，别让 `L` 一符两义。

### 2. `s` —— 同符号两读：份额上限（数值） vs 教训个体

- 数值读法：`MEM-04` `share(injected) ≤ s`。
- 个体读法：`MEM-09/10/11/12` 的 `lesson(s)`、`form_of(s)`、`no_lesson(s)`、`scope_of(s)`。
- 触发证据：按自然的个体读法赋 `s="s1"` → `MEM-04 => EvalError: ≤ 右式 不是有理数：'s1'`。
- 本模型取 `s=800`——用「数值个体」让两种读法同时成立（无类型值空间下合法，但不是类型纪律）。

### 3. `m` —— 同符号两读：召回倍数（数值） vs 记忆个体

- 数值读法：`MEM-08` `count(candidates(q)) ≥ req_count(q) * m`（乘法）。
- 个体读法：`MEM-01/03/04/05/06/13/14/15` 的 `V(m,t)`、`J(m,m2)`、`usage(m)`、`inject(m)` 等。
- 触发证据：按自然的个体读法赋 `m="m1"` → `MEM-08 => EvalError: * 右式 不是有理数：'m1'`。
- 本模型取 `m=5`（同 §2 的权宜）。

### 4. `I` —— 元语言重载：类名位 vs 基础件集合（layer-boundary）

- `ONT-01` 的 `(In : I → Fmt)` 里 `I` 是**类名**（类型标注的右值），`ONT-02/ONT-09` 里 `I` 是
  **基础件集合**（`imports(d) ⊆ I`、`i ∈ I`）。
- 当前求值器把类型标注按注释记真（只求左名字位），所以不报错；**若求值器改按运算符求值
  `I → Fmt`，会报「求值不支持这个运算符：→」**。本模型给 `I` 同时备了集合赋值，故今天无碍。
- 这是记号层重载，不是公式层互斥，单列备查。

### 查过但不构成跨类（避免漏报也避免凑数）

- `gate`（nameplate-registry）：`NPL-06` 实际解析成 `(dedup = gate(reg)) ∧ audit.run(...)`，
  `NPL-12` 是 `gate(s) ≠ nil`——两处都按「值」读，非布尔谓词，不跨类。
- `h`（intent）：`INT-01` 当历史、`INT-21..26` 当假设，但两处都只是不透明实参，同一个体即可，
  不产生类型错误。
- `s` 在 `CTX-12` 是量词绑定变量（域 `[domains] s`），与 memory 的自由变量 `s` 是不同层，不冲突。

**计：硬冲突 1 条（L）；同符号两读 2 条（s、m）；元语言重载 1 条（I）。合计 4 处点名，其中会互斥的 1 条。**

## 四、坑（给下一本参考）

1. **类型标注也进自由变量扫描**：`(In : I → Fmt)` 让 `free_vars` 抽出 `In／Out／Fmt`；不赋值则
   同书一致性判黄「整册模型缺自由变量赋值」。layer-boundary 因此补了三个名字位赋值。
2. **跨书父公式必须在同一模型里为真**，否则判边时「前提不成立」被跳过，边仍判不了。
   本批 memory 的模型因此把 12 条父公式的个体值一并做真。
3. **显式量词域（`Σ s2 ∈ S`）的 `S` 是自由变量**，要 `[assign]` 成有限集合；`[domains]` 只覆盖
   无显式域（`∀ pi .`）的绑定名，两者别混。
4. **空量词域是合法有限模型**：memory 用 `[domains] e = []` 让 AGT-03 的集合读法空转——
   这是 §三.1 硬冲突的权宜，报告已点名，不是无损和解。
5. **精确有理纪律拒浮点**：TOML 的 `0.8` 是 float，`as_rat` 直接拒；一律写字符串 `"4/5"`／`"9/10"`。
6. **数值个体**：`s=800`、`m=5` 这类写法让「数值位 vs 个体位」两读并存；合法但非类型纪律。
7. `py/gates.py` 会往 `core/law/gate-ledger.ndjson` 追加一行（本次跑完已 `git checkout` 还原，
   不让台账行混进施工提交）。

## 五、门禁对照（只跑一次 `py/gates.py`）

- 结果：**28 道门，26/28 绿**，退出码 1（`{"tool":"gates","status":"reject","detail":{"failed":["聊天口","执法登记"]}}`）。
- 两道红门与 P5-C 基线一致，均非本批引入：
  1. **聊天口**：`[model-assets] 拒载点名：tower_onnx：缺件（缺件：不在盘）`——模型资产未在本机。
  2. **执法登记**：`门禁台账过旧：最新行 commit a0cf83716922 ≠ HEAD 5c4f3c7c344e——在 HEAD 干净树上重跑`。
- 与本批直接相关的门全绿：自检、见证、推导、覆盖、核签、Lean、防漂、接门等。
- 未跑第二趟全量门（按任务书纪律；收口 close 会自行跑两趟并对照基线）。
  close 的两趟读数与本单趟的差异（补笔未做导致「自报」红）见 §七，已逐项交代。

## 六、下一步

1. 剩余 7 本仍黄（按判不了数）：lease 14、anchor-algebra 13、evolution-control 12、
   roundtrip-closure 8、blobstore 2、session-convergence 1、evidence 0（边判不了计）。
   照同一套办法可继续压。
2. `L` 一符两义按裁定改法源（账本改 `ledger` 或上限改 `L_max`），并重渲受影响公式的 Lean／视图面；
   `s`／`m` 的数值位正名可一并议。
3. 若要让「已判定」更有分量，可把关键模型从单元素域扩到多元素，或对同一模型做多赋值抽样。

## 七、收口 close（实测）

命令：

```
env PYTHONPATH=py python3 py/taskbook.py close \
  --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p5d1-bookmodels \
  --branch law/p5d1-book-models --base integ/p0-p6
```

结果：**1/5 绿、4/5 红**（close 只核验，不合并；实测于 commit `6af5fe3`）。原样读数：

```
基线红名单来源：台账最近一行（commit=a0cf8371）（1 道红）
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件
       （找 runtime/tests/test_*.py、runtime/proofs/**、experiments/rigs/**/test_*.py）
      复现：git log --oneline master..HEAD && git diff --name-only master...HEAD
  ✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名（test_*.py）
  ✗ gates 两趟对照（第二趟不劣于基线红名单）——第二趟比基线多红：自报、执法登记
      第二趟红：["自报", "聊天口", "执法登记"]；基线：["聊天口"]
  ✗ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——AGENTS.md 重渲后与提交里那件不同
  ✓ commit 信息含批号/规范前缀——前缀「docs」＋批号描述在位＋主题行合固定模板
── 合计：4/5 项红（close 只核验，不合并）
```

**为什么不硬凑、逐项交代：**

1. **考题件两项红是纯数据轨的结构性结果**：任务铁律只许新增 `py/witness/book-model/` 下的文件，
   本批相对 `integ/p0-p6` 的 diff 因此只有 4 个模型 toml＋本报告，没有 `runtime/tests/test_*.py`
   等考题件（P5-C 的 `test_derive_book_model.py` 已在基线里，不算本批新增）。要让这两项绿，
   必须新增一件考题——与铁律冲突，故如实记红，不硬凑、不偷偷越界。
2. **补笔红**：本报告落在仓根后，`AGENTS.md` 的「仓根地图」段少列了它；正确的补笔是跑
   `py/guide.py --agents` 并提交生成物 `AGENTS.md`——那是改仓根生成物，铁律不许，故未做。
   实测差异只有一行（地图根文件清单加入 `REPORT-p5d1-book-models.md`），与公式／模型无关。
3. **gates 对照红**：第二趟多出的「自报」即上条补笔未做；「执法登记」是级联红——台账最新行
   commit `a0cf8371` ≠ 当时 HEAD，而三查②又把上一行里「自报=reject」判为钉面不真绿。
   本批自己的门两趟都绿（推导、见证、覆盖、自检、接门等），与 §五的手动单趟读数一致。
4. **绿的一项**：提交前缀合仓规。

close 跑出的 `core/law/gate-ledger.ndjson` 台账行按 P5-C 同规未扫进施工提交（已还原工作区改动）；
本批的实质产物只有 4 个整册模型 toml 与本报告，未 merge、未碰主检出。
