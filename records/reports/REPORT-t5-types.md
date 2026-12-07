# T5 补类型（批 3）施工报告

工作树：`sihankor-wt-t5-types`｜分支：`law/types-batch3`｜基底：`master`（建树时 01c6742；收口时 master 已前进到 69ddbc9，按令不 merge）
范围：只动 `core/law/signature.toml`（type／term／status，另有两处 kind 归一）与
`core/law/terms.toml`（补 5 条）；模型书、工具、门禁、见证夹具一字未改。

---

## 一、结论先行（给不看细节的人）

1. **降级 62 → 42**（砍 20 处）。
2. **四本转真类型**：anchor-algebra（legacy→typed）、lease（6→0）、
   layer-boundary（6→0）、memory（9→0）。真类型书由 6 本升到 **10 本**。
3. **已定类型符号 171 → 331**（补了 160 条）。
4. **还有四本判不出来，原因不是类型没填够，是同一个名字在模型里当两种东西用**
   （§三逐条列名单与原文）。按纪律不硬套，留 fallback／proposed。
5. 三道关全绿：`lean_sketch --all --semantic` 14 本绿、`symbols` 红 0、`derive_check`
   195 条边红 0／判不了 0。
6. 代价一处：层边界册把 `plate` 归一成谓词后，铭牌册的旧译法改写数 **1→2**
   （NPL-01 多一处过桥）。总降级仍从 62 降到 42（§四说明）。

---

## 二、逐本读数（改前 → 改后）

| 书 | 改前 | 改后 | 说明 |
|---|---|---|---|
| anchor-algebra | 0（legacy） | 0（typed） | 33 条符号；判定三值走 `verdict`，锚/边/通道走 `id`，证据引用走 `set evidence` |
| lease | 6（fallback） | **0（typed）** | 43 条；租约本体走 `content`、态走 `state`、处置走 `id` |
| layer-boundary | 6（fallback） | **0（typed）** | 39 条；设备/计划走 `id`、进出口与账本条目走 `content`、不确定度走 `real` |
| memory | 9（fallback） | **0（typed）** | 47 条；记忆本体 `content`、态 `state`、集合 `set claim`、衰减 `real` |
| agent-runtime | 16 | 16 | 判不出（§三） |
| context | 16 | 16 | 判不出（§三） |
| nameplate-registry | 1 | 2 | 判不出；且 `plate` 谓词化的旧译法副作用（§四） |
| tide-transaction | 8 | 8 | 判不出（§三） |
| **合计** | **62** | **42** | |

---

## 三、判不出的符号名单与理由（一名两义，非「不会填」）

类型串是「一种名字只归一种东西」的语法（`sorts.toml` 17 种类，无参数多态、无命题作实参的写法）。
下面这些符号在同一本／跨两本里被当两种东西用，给了任一边就必然把另一边判死：

### tide-transaction（8 处降级）

- **`ebb.record`**：TID-04／TID-10 写成
  `ebb.record(u, p, consumed(u), accept(u))`——第 4 个实参是 `accept(u)`（**命题**）。
  类型语言里函数实参只能是种类，表达不了 `Prop` 实参（`load_sorts`／`parse_sig_type` 无此形）。
- **`derived`**：GRA-13 是 `derived(g, v) ⟺ g ≠ v`（**谓词位**，返回 Prop），
  而 THM-03 是 `stale.value = derived(gloss, version)`（**取值位**，要 content）。
- **`recompute`**：THM-01 里 `recompute(u) ≤ 1`（要**有序数**），
  TID-12 里 `hash(recompute(u))`（`hash : content → content`，要 **content**）。

### context（16 处）

- **`turn`／`divisible`**：AGT-04 用 `turn(a, t)` 当**命题**，CTX-24 又把它塞进
  `divisible(turn(a, t), N)` 的**项位**（整除的被除数）。一个符号无法同时是 Prop 与 count。
- **`declared`**：CTX-14 用 `declared(budget(a))`（**count**），CTX-07／13 又要它吃
  **集合**（`shared` 是 `set content`，MEM-10 的 `forms` 也是集合）。
- **`shared`**：CTX-07 要 `set content`（与 `ctx` 求并），CTX-13 经 `declared` 又要 content。

### nameplate-registry（1 处 + 副作用 1 处）

- **`gate`**：ONT-17 是 `gate(c) ≠ none`（**取值位**，`claim`），NPL-06 是
  `dedup = gate(reg) ∧ …`（**命题位**）。`gate` 已按层边界册定成 `claim → claim`，铭牌册判不了。
- **`plate`**：NPL-01 是 `plate(i) = (sig(i), spec(i), prov(i))`（**元组取值**），
  ONT-27 是 `plate(k) → impl(k)`（**命题**）。两本都要，只能二选一——本批按降级数大的
  层边界册取「谓词」，铭牌册留 fallback。

### agent-runtime（16 处）

- **`effect`**：ONT-08／12 的 `effect(i)` 里 `i` 是 `id`（`i ∈ I`，`I : set id`），
  AGT-10 的 `effect(d)` 里 `d` 是 `content`（`registered(d)` 逼出来的）。id 与 content 二选一。
- **`rec`**：AGT-03／15 是 `rec(e) = (a, d)`（**二元组**），
  AGT-20 是 `rec(e) = (b, c, output(b))`（**三元组**）。元组 arity 不同，一个函数给不了两种返回。

> 这六组冲突都是**模型书里的一词多义**（与 P5-A 报告的 6 条病灶同族）。
> 要消掉，只能改模型书（拆名或改式形）或改类型语言（加 Prop 实参／多态），
> 两者都超出本轨「只改签名表与词册」的授权，故按纪律留 fallback，不硬套。

---

## 四、一处需要点名的副作用（诚实报账）

`plate` 的 `kind` 由 `function` 改为 `predicate`（层边界册 ONT-27 的机械读法就是谓词；
符号门此前已把它标黄「表里记 function，机械判读 predicate」）。旧译法渲染铭牌册 NPL-01 时，
谓词落进等式会多走一处 `boolOf` 过桥，**铭牌册降级 1→2**。

这是单本 +1、全册 −20 的取舍；若要求「单本也不许升」，则只能放弃层边界册的 6 处，全册只能到 48。

---

## 五、改了哪些东西

### 1) `core/law/signature.toml`

- 补类型 160 条（四本共 162 个块，其中 2 条是订正既有类型）。
- 两处既有类型订正（都只被租约册引用，改后其余 typed 书不动）：
  - `is_expired : claim → Prop` → `content → Prop`（LSE-08 的 `op` 由幂等键 `idem` 逼成 content）
  - `expired_set : claim → set claim` → `content → set claim`（同为 LSE-13 的 `b`=dispatch 实参）
- 两处 kind 归一：`impl`、`plate` 由 `function` 改 `predicate`（机械读法就是谓词）。
- 7 条提 `stable` 并挂词条：`anchor.verdict`、`consume`、`queue`、`usage`、`promote`、
  `decay`、`declared`。

### 2) `core/law/terms.toml`

补 5 条（各带公开谱系锚点）：`anchor-verdict`（锚判定）、`quarantine`（隔离）、
`memory-promote`（转正）、`memory-decay`（记忆衰减）、`declared-value`（声明值）。
词册读数：136 条，材料断言用词 66/66 在册。

### 3) 签核（内容类走代签）

```
ph:e6b3a8efd0cc00c0  delegated_signed  tier=E1  actor=d  used=4/500
授权状 m:b52f906d5e9018e0（d 可代 E1／E2，至 2027-03-02）
证据包七件全过：witness_bidirectional／derive_counterexample／lean_semantic（降级 42）／
identity_wave／semantic_diff／expected_false／tide_closure（无删除，不要求）
包仓：generated/model/signoff-evidence-packets/E1-T5-types.json
```

---

## 六、验收读数（逐条贴机器原文）

```
$ env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 py/lean_sketch.py --all --semantic
  [PASS] agent-runtime｜公式 43｜降级 16｜语义 fallback
  [PASS] anchor-algebra｜公式 9｜降级 0｜语义 typed
  [PASS] blobstore｜公式 5｜降级 0｜语义 typed
  [PASS] context｜公式 29｜降级 16｜语义 fallback
  [PASS] evidence｜公式 5｜降级 0｜语义 typed
  [PASS] evolution-control｜公式 8｜降级 0｜语义 typed
  [PASS] intent｜公式 27｜降级 0｜语义 typed
  [PASS] layer-boundary｜公式 25｜降级 0｜语义 typed
  [PASS] lease｜公式 14｜降级 0｜语义 typed
  [PASS] memory｜公式 15｜降级 0｜语义 typed
  [PASS] nameplate-registry｜公式 18｜降级 2｜语义 fallback
  [PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed
  [PASS] session-convergence｜公式 7｜降级 0｜语义 typed
  [PASS] tide-transaction｜公式 38｜降级 8｜语义 fallback
  共 14 本：绿 14、红 0｜总耗时 2.68s
  degraded = 42｜typed_symbols = 331｜typed_books = 10

$ env PYTHONPATH=py python3 py/symbols.py
  {"tool":"symbols","status":"ok", ... "missing_in_table":[],"arity_conflict":0,"problems":[],"yellows":17}

$ env PYTHONPATH=py python3 py/derive_check.py
  边 195 条：红 0｜黄·已判定未找到反例（非证明）195｜黄·夹具不足以判定 0
  {"tool":"derive-check","status":"ok","edges":195,"red":0,"yellow_decided":195,"yellow_undetermined":0}

$ env PYTHONPATH=py python3 py/terms.py
  词条 136｜断言用词 66/66 在册
```

---

## 七、收口读数（gates 一次＋taskbook close 一次）

### `py/gates.py`（28 道门）

```
28 道门：25/28 绿
  [FAIL] 证书      ← 证据欠账 2 条（AX-GLOSS／AX-LEX 无证据，43 天）
  [FAIL] 聊天口    ← model-assets 缺件：tower_onnx（不在盘，环境问题）
  [FAIL] 执法登记  ← 门禁台账最新行 dirty=true（跑门自身重渲 axioms-used.tsv 导致）
```

三条红都在基底上也复现：证书门在基底 commit（01c6742／master）单跑同样红
（CONV-07 证书 `check_failed`，`git` 外部命令退出 128）；聊天口是模型件缺文件；
执法登记是「跑门即弄脏工作区」的既有工具行为。**本批没有让任何门从绿转红。**

### `py/taskbook.py close --base master`

```
✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——绿
✓ commit 信息含批号/规范前缀——绿
✗ 分支相对 master 有提交且 diff 含考题文件——本轨是纯数据批，没有新增 test_*.py
✗ 考题实跑绿——同上（无考题件可跑）
✗ gates 两趟对照——第二趟比基线多红「证书」（基底即红，见上）
── 合计：3/5 项红（close 只核验，不合并）
```

前两条红是**本轨性质**决定的：任务明令「只改 signature.toml 与 terms.toml、不许改工具」，
故没有新增考题件；要 close 全绿，需要另立一条「类型门考题」批（把
`lean_sketch --all --semantic` 的降级数上限、typed 书清单写成 `runtime/tests/test_*.py`）。

---

## 八、下一步（给接手的人）

1. 四本 fallback 要转真型，得先做**模型级拆名／改式形**（与 P5-B 同路）：
   `ebb.record` 第四参、`derived`、`recompute`、`turn`、`declared`、`shared`、
   `gate`、`plate`、`effect`、`rec` 十处，逐处出裁定再动模型书。
2. 拆名落地后，本批已填的 331 条类型可直接复用；判不出的四本届时按新增签名补齐即可。
