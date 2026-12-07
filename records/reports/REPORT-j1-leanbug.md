# J1 混排误升红修复报告（AGT-17）

> 工作树 `sihankor-wt-j1-leanbug`｜分支 `fix/lean-mixed-fallback`｜租约 `ls-2edc0ca96a0227bb`｜基底 `master@56c011e`
> 范围：工具面（`py/lean_sketch.py`）＋生成物重渲＋回归考题；**不动法源、不改签名、不需要签核**。

---

## 〇、结论先行

1. **退出码回到 0**：`lean_sketch --all --semantic` → **14 本绿、红 0、exit 0**；`detail.engine_disagreement` = **[]（0 条）**。
2. **根因是引擎的翻译漏写，不是签名矛盾**：合一（unify）已经按 H1 的 `id→content` 子类型放行了，但生成 Lean 文本时**没有把 coercion 显式写出来**。Lean 的 `Eq a b` 是齐次的（由 `a` 钉死 `α` 后要求 `b : α`），不会从右侧反向插 `Coe`，所以 `Eq (wo s : SId) (wo.snap … : SContent)` 必红。**真正错位的位置不是 `wo.sealed`，是 `wo(s) = wo.snap(intent.envelope(h))` 这个等式的两侧**（H3 把 `wo.sealed` 改成 `id` 后，`wo.sealed(wo(s))` 本来就是对的）。
3. **选了「两条都做」**：先把引擎修对，让 AGT-17 在不改签名的前提下**真被 Lean 接受**（不是降级蒙混）；同时按工单口径补上**单条 Lean 拒收 → 回退旧译法＋计数留痕**的安全网，保证以后不会再出现「一本书一条错杀全册」。
4. **读数不升**：总降级 **34（不变）**、未定类型公式 **23（不变）**、coercion 20 次。推导 195 边红 0、见证 728/728、符号门 ok、门禁 26/28（两红为基线既有，见 §五）。

---

## 一、根因（先核实再动手）

### 1-1 现场

失败行（修复前）：

```lean
axiom F_AGT_17 (s : SId) : (… (Eq (Coerced.wo s) (Coerced.wo.snap (Coerced.intent.envelope h))) …)
```

Lean 原文：

```
agent-runtime.lean:269:99: error: Application type mismatch: The argument
  Coerced.wo.snap (Coerced.intent.envelope h)
has type SContent but is expected to have type SId
in the application
  Coerced.wo s = Coerced.wo.snap (Coerced.intent.envelope h)
```

签名侧（未改一字）：

| 符号 | 签名 |
|---|---|
| `wo` | `id -> id` |
| `wo.snap` | `set claim -> content` |
| `intent.envelope` | `id -> set claim` |

所以等式是 `id = content`，正是 H1 立的唯一子类型边 `id→content` 该管的地方。

### 1-2 引擎哪里错了

H1 的合一（`Inferencer.unify`）在两侧种类不同时：

- 实际 `id`、期待 `content` → **放行并记一次 coercion**；
- 反向 → 照旧 `Unresolved`。

问题在**文本侧**：`Inferencer.text()` 对 `=`／`≠` 只写 `(Eq left right)`，**没有把刚记账的那次 coercion 套到实际项上**。`Coerced` 命名空间里的 `Coe SId SContent` 实例只保证「函数实参位」Lean 会自动插转换；`Eq` 的第一个参数把类型钉死后，第二个参数不会反向转换——于是**引擎判绿、Lean 判红**。

正确译法（修复后）：

```lean
(Eq (coerce_id_content (Coerced.wo s)) (Coerced.wo.snap (Coerced.intent.envelope h)))
```

`coerce_id_content : SId → SContent` 本来就是渲染器为这条子类型边声明的真公理，不是新放宽的类型检查。

### 1-3 判定

- **不是签名矛盾**：`wo : id -> id` 与 `wo.snap : set claim -> content` 各自自洽，等式两侧靠「引用可取值为内容」的既有法则对齐。
- **是引擎合一后的翻译漏写**：合一记账了，文本没执行。
- **也不是 H3 的锅**：H3 改 `wo.sealed` 只是让这条公式从旧卡点走到等式卡点，等式这个坑 H1 就已埋下。

---

## 二、改了什么（`py/lean_sketch.py`）

1. **引擎修正（根治）**
   - `Inferencer` 新增 `eq_coerce`：`＝／≠` 在合一时若靠 coercion 放行，记下该节点的转换边。
   - `text()` 对 `＝／≠` 左侧套 `coerce_<from>_<to>`；其余算子零改动。
   - 方向纪律不变：只有「实际 id、期待 content」放行；`content = id` 继续判 `Unresolved`（自证负例仍被杀）。

2. **单条回退安全网（口径要求）**
   - 新增 `render_semantic_checked()`：渲染 → Lean 试编译 → 若拒收，**只把那几条**「引擎判可类型化、Lean 拒收」的公式降到旧译法，其余真类型公式保留（`render_book_semantic` 新增 `lean_rejects`／`promote` 参数），再重跑 Lean，直到绿或无进展。
   - **归不到具体公式的错误不回退**：保持红，不许吞（单测覆盖）。
   - **计数留痕**：生成文件头每本都写一行
     `引擎/Lean 判定不一致 N 条（fact_id…）：引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。`
     零条也写（`（无）`），让分歧永远可见。
   - JSON：每本书 `engine_disagreement` 列表＋顶层 `engine_disagreement`／`engine_disagreement_count`。
   - 回退不改类型检查：留在 `Coerced` 命名空间里的公式必须被 Lean 真接受才留下。

3. **回归考题**（`experiments/rigs/j1-lean-fallback/test_j1_lean_fallback.py`，4 例）
   - AGT-17 文本必须含显式 `(coerce_id_content (Coerced.wo s))`；
   - agent-runtime 真跑 Lean 必须 exit 0 且分歧 0；
   - 模拟 Lean 拒收一条 → 只回退该条、头注计 1 条、另一条仍真类型；
   - 归不到公式的错误 → 保持红、`engine_disagreement` 为空。

---

## 三、安全网真的能接住（反证实验）

把引擎修正临时关掉（`_eq_operand` 恒等返回）再跑 agent-runtime：

```
[PASS] agent-runtime｜公式 43｜降级 13｜语义 fallback｜402 行｜exit 0
引擎/Lean 判定不一致 1 条（agent-runtime/AGT-17）
"engine_disagreement": ["AGT-17"]
```

即：**即使将来再有同类「引擎绿、Lean 红」，也是单条回退＋记账＋整册不红**，不是整本书被一条错杀。实验后已恢复修正，复跑 0 条分歧。

---

## 四、验收（原样摘录）

### 4-1 `lean_sketch --all --semantic`

```
  [PASS] agent-runtime｜公式 43｜降级 13｜语义 fallback｜407 行｜0.24s｜exit 0
  [PASS] anchor-algebra｜公式 9｜降级 0｜语义 typed｜99 行｜0.22s｜exit 0
  [PASS] blobstore｜公式 5｜降级 0｜语义 typed｜64 行｜0.19s｜exit 0
  [PASS] context｜公式 29｜降级 13｜语义 fallback｜290 行｜0.22s｜exit 0
  [PASS] evidence｜公式 5｜降级 0｜语义 typed｜65 行｜0.2s｜exit 0
  [PASS] evolution-control｜公式 8｜降级 0｜语义 typed｜95 行｜0.21s｜exit 0
  [PASS] intent｜公式 27｜降级 0｜语义 typed｜199 行｜0.21s｜exit 0
  [PASS] layer-boundary｜公式 25｜降级 0｜语义 typed｜180 行｜0.2s｜exit 0
  [PASS] lease｜公式 14｜降级 0｜语义 typed｜139 行｜0.21s｜exit 0
  [PASS] memory｜公式 15｜降级 0｜语义 typed｜141 行｜0.19s｜exit 0
  [PASS] nameplate-registry｜公式 18｜降级 1｜语义 fallback｜147 行｜0.21s｜exit 0
  [PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed｜101 行｜0.19s｜exit 0
  [PASS] session-convergence｜公式 7｜降级 0｜语义 typed｜78 行｜0.19s｜exit 0
  [PASS] tide-transaction｜公式 38｜降级 7｜语义 fallback｜289 行｜0.2s｜exit 0
  共 14 本：绿 14、红 0｜总耗时 5.72s
  引擎/Lean 判定不一致 0 条（无）
```

`detail` 关键数：`red: []`｜`degraded: 34`｜`typed_symbols: 572`｜`coercions: 20`｜
`typed_books` 10 本｜`fallback_books` 4 本｜`engine_disagreement: []`｜`engine_disagreement_count: 0`。

**未定类型公式 23 条（与基线一致）**：agent-runtime 6／context 8／nameplate 6／tide 3。

### 4-2 其余门

```
derive_check：EXIT=0｜"edges": 195, "red": 0, "undetermined": 0
witness：     EXIT=0｜夹具 699 条，728/728 项通过
symbols：     EXIT=0｜"arity_conflict": 0, "problems": []
```

### 4-3 回归考题

```
J1LeanFallbackTest：Ran 4 tests … OK
H1SubtypeTest：    Ran 4 tests … OK
```

---

## 五、`py/gates.py`（提交后跑，终读数）

```
28 道门：26/28 绿
```

两红均为**基线既有**，与本批改动无关：

- **证书**：`CONV-07`／`CONV-01` 的 `mathlib 包未装配`（`env_missing`；未验，非证明失败），H3/H5 报告同款；
- **执法登记**：门禁台账最新行 `dirty=true`／commit 与 HEAD 不一致（gates 自身跑 `lean_sketch --all`
  会重写生成物，把树弄脏后才落台账行），H3/H5 报告同款。

**一个操作注记（给下一个人）**：`py/hooks/pre-commit` 与 `py/gates.py` 里跑的是
`lean_sketch --all`（**无** `--semantic`），会把 `generated/lean/` 重写成旧译法；
本批提交按仓内既有口径以 `--semantic` 重渲后入库（提交后再次 `--semantic` 重渲把工作树复原）。
若后续提交发现 `generated/lean/` 变回旧译法，是钩子的已知行为，不是本批回退。

---

## 六、与并行 I1 批的关系（施工期间 master 前进）

开工基底是 `master@56c011e`；施工期间另一会话把 **I1 批** 合入 master（`22ecbef`）。
I1 把 `wo.snap` 的签名从 `set claim -> content` 改成 `set claim -> id`——AGT-17 在**签名面**
就不再触发 `id = content` 的等式转换，故 I1 自己的读数也是 14 本绿（降级 30、未定 17）。

本支按开工基底施工（红线复现、根因、修法都成立），同时已做**跨批兼容核验**：
用 I1 的法源＋本支的 `py/lean_sketch.py` 在临时副本复跑 → **14 绿、降级 30、未定 17、
引擎/Lean 分歧 0**；本支回归考题也已改成**不绑具体签名的同构等式**（`st_idv = st_ct(st_idv)`），
两套法源下均 4/4 通过。I1 未改 `py/lean_sketch.py`，代码面无冲突；
合并后只需按 master 法源重渲 `generated/lean/` 与 `AGENTS.md`。

---

## 七、提交清单（细粒度，未 merge）

1. `fix(lean): 齐次等式显式写出 coercion（AGT-17 真类型化）＋单条 Lean 拒收回退留痕`
2. `test(j1): 混排误升红回归四例（引擎修正／真编译／单条回退／错误不吞）`
3. `chore: 语义档重渲 14 本（H3/H5 签名合并后首次重渲；AGT-17 真类型化；头注新增判定不一致计数）`
4. `docs: J1 报告入仓根＋AGENTS 重渲`（两份：报告本体、AGENTS 收入报告清单）
5. `docs: 报告补门禁终读数与 --semantic 重渲操作注记`

不 merge；close 以 `--base master` 另行收口。

---

## 八、收口闸 close（`--base master`）

```
── 合计：1/7 项红（close 只核验，不合并）
```

6 项绿：分支有提交＋考题件、考题实跑绿、补笔重渲 diff 空＋handbook 绿、commit 前缀、
泄漏筛（report-only）。唯一红是 **gates 两趟对照**：实测红 `[证书, 执法登记]`、台账基线红
`[聊天口, 执法登记]`，`delta=0`，但「证书」不在基线差分带适用范围（未验＝mathlib 环境缺件，
非本批引入）。**close 本身不影响本支交付**；合并后若基线台账换到含「证书」的行即自洽。
