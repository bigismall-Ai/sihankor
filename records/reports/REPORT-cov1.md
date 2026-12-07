# 类型覆盖率分片 1 施工报告（REPORT-cov1）

工作树：`sihankor-wt-cov1`｜分支：`law/types-cov1`｜基底：`master`（建树时 `f96a334`）
租约：`ls-85d7aef8525b839c`｜范围：只动 `core/law/signature.toml` 与 `core/law/terms.toml`
（另随签核账 `core/law/signoffs.ndjson` 与证据包四件、生成物 AGENTS 重渲——见 §七）。

---

## 一、结论先行（给不看细节的人）

1. **填了 53 个符号的类型，留 2 个 `proposed`**（`declared_risk`、`plate_at`，理由见 §三）。
2. **降级 39 → 39**（不升）。**这是预期**，不是白干：降级按「整本书」计，一本里只要还有一个
   符号没类型就整本退旧译法；本片 55 个符号散在四本 fallback 书里，其余符号归另三片，
   所以本片单独落地时一本书也翻不了。**本片真正交付的是「类型层已就位、且不自相矛盾」，
   等四片合并才是翻书时点**（六条本片内的公式已经能单独定型，见 §二）。
3. **符号门绿、`arity_conflict = 0`**；**推导 195 边、红 0、判不了 0**。
4. **已定类型符号 331 → 384**（+53）；词册 145 → 191 条（+46，复用既有 7 条）。
5. **没有碰清单外的任何符号**（机械对表：改动恰 53 个、全部在 `slice1.txt` 内，字段只动
   `type`／`status`／`term`；见 §六）。
6. **一处结构性发现**：旧报告说 `ebb.record` 因「函数吃命题实参」判不了；S1 落了第 18 种类
   `prop` 之后这一条**现在可以填了**，本片已按 `id -> id -> content -> prop -> content` 填入。

---

## 二、前因后果（多会话并行，先交代来龙去脉）

- **为什么开始**：Lean 骨架要「真类型」不要「无约束桩」。`T5 补类型` 把降级从 62 砍到 42，
  剩 39 处卡在「同一个名字在模型里当两种东西用」。S2／S3 的拆名批（`turn`、`plate`、`recomputed`、
  `rec`、`derived`）与 S1 的 `prop` 种类批，正是为解这些冲突铺路。冲突解掉后，剩下的
  **未类型符号（243 个）**按符号哈希切成四片并行补类型，本片是第 1 片（55 个）。
- **做了什么**：按 `sorts.toml` 的 18 个种类、照 `py/lean_sketch.py` 的 `type` 语法
  （谓词只写参数、函数最后一段是返回），给 53 个符号填 `type`、提 `stable`、挂词条；
  2 个判不了的如实留 `proposed`。
- **结果如何**：三道验收全绿（§四）；四本书仍 fallback（降级 39 不动），但**本片内的六条
  公式已能单独定型**：`CTX-08`、`CTX-15`、`NPL-09`、`TID-14`、`AUD-07`、`GRA-13`。
- **下一步**：另三片合并后，四本 fallback 书按 `REPORT-p5a-heavy-types.md` 的同款口径重验；
  本片在 §五列了跨片接口的类型选择，供合并时对表。

---

## 三、判不出的两个符号（名单＋理由，不硬套）

### 1) `plate_at`（function，2 元）

`AGT-15` 原文：

```
(declared_effect(e), declared_risk(e)) = plate_at(epoch(sess(e)), subj(e))
 ∧ plate_sha(e) = hash(canon_tuple((subj(e), declared_effect(e), declared_risk(e))))
 ∧ declared(declared_effect(e)) ∧ declared(declared_risk(e))
```

同一实参 `declared_effect(e)`／`declared_risk(e)` 被两处要求成两种东西：

- `declared : set content`（既有类型，非本片可改）要求它们返回 **`set content`**；
- `canon_tuple : prod content (prod content content) -> content` 要求三元组三格都是 **`content`**。

`set content ≠ content`，**书里自相矛盾，没有任何一种类型能同时满足两边**。给 `plate_at` 定
`prod (set content) (set content)` 会把 `canon_tuple` 判死；定三格 `content` 会把 `declared`
判死。因此 `plate_at` 留 `proposed`。

### 2) `declared_risk`（function，1 元）

同一个 `AGT-15` 矛盾的另一半：既作 `declared(...)` 的实参（要 `set content`），又进
`canon_tuple` 的三元组（要 `content`）。与 `plate_at` 同因，留 `proposed`。

> `subj` 虽然也出现在同一式里，但三处用法都只要求 `content`（`plate_at` 的第 2 实参、
> `canon_tuple` 的首格），**无冲突，已填 `content -> content`**。

**消掉这两条的口子不在本轨授权内**：要改模型书（拆名，例如把「声明的风险集合」与
「铭牌里的风险格」拆成两个名），或改类型语言（加集合→元素的投影／多态）。本片按纪律不越权。

---

## 四、验收读数（逐条贴机器原文）

环境：`env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH"`，在分支 HEAD 上跑。

### 1) Lean 语义档

```
  语义档：开｜种类 18｜已定类型符号 384｜未定类型符号 199
  [PASS] agent-runtime｜公式 43｜降级 16｜语义 fallback｜394 行｜exit 0
  [PASS] anchor-algebra｜公式 9｜降级 0｜语义 typed｜98 行｜exit 0
  [PASS] blobstore｜公式 5｜降级 0｜语义 typed｜63 行｜exit 0
  [PASS] context｜公式 29｜降级 15｜语义 fallback｜284 行｜exit 0
  [PASS] evidence｜公式 5｜降级 0｜语义 typed｜64 行｜exit 0
  [PASS] evolution-control｜公式 8｜降级 0｜语义 typed｜94 行｜exit 0
  [PASS] intent｜公式 27｜降级 0｜语义 typed｜198 行｜exit 0
  [PASS] layer-boundary｜公式 25｜降级 0｜语义 typed｜179 行｜exit 0
  [PASS] lease｜公式 14｜降级 0｜语义 typed｜138 行｜exit 0
  [PASS] memory｜公式 15｜降级 0｜语义 typed｜140 行｜exit 0
  [PASS] nameplate-registry｜公式 18｜降级 1｜语义 fallback｜144 行｜exit 0
  [PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed｜100 行｜exit 0
  [PASS] session-convergence｜公式 7｜降级 0｜语义 typed｜77 行｜exit 0
  [PASS] tide-transaction｜公式 38｜降级 7｜语义 fallback｜284 行｜exit 0
  共 14 本：绿 14、红 0｜总耗时 3.33s
```

末行 JSON 关键数：`"degraded": 39`、`"typed_symbols": 384`、`"typed_books"` 10 本、
`"fallback_books": ["agent-runtime","context","nameplate-registry","tide-transaction"]`、`"red": []`。

### 2) 符号门

```
status ok｜公式 255｜符号 541｜表行 583｜missing_in_table []｜arity_conflict 0｜double_read 0｜problems []
```

### 3) 推导门

```
status ok｜edges 195｜red 0｜yellow_decided 195｜yellow_undetermined 0
books_ok 14｜books_yellow []
```

---

## 五、55 个符号的最终类型（供合并对表）

| 符号 | kind | arity | type | status | term |
|---|---|---|---|---|---|
| `G_orch` | meta | 0 | `set id` | stable | orchestration-graph |
| `G_prov` | meta | 0 | `set id` | stable | provenance-graph |
| `Tide` | function | 1 | `id -> content` | stable | tide-outcome |
| `appears` | predicate | 2 | `content -> content` | stable | verbatim-appearance |
| `changed` | predicate | 2 | `content -> time` | stable | section-changed |
| `charter` | function | 1 | `id -> content` | stable | charter |
| `close_after` | function | 1 | `id -> count` | stable | close-after |
| `cold_face` | function | 2 | `id -> time -> set content` | stable | cold-face |
| `covers` | predicate | 2 | `set id -> id` | stable | task-coverage |
| `ctx.refs` | function | 1 | `content -> set content` | stable | ctx-refs |
| `ctx_recorded` | predicate | 2 | `id -> time` | stable | ctx-recorded |
| `dead` | predicate | 1 | `id` | stable | dead-edge |
| `declared_risk` | function | 1 | — | **proposed** | — |
| `decompose` | predicate | 1 | `id` | stable | task-decompose |
| `defined` | predicate | 1 | `count` | stable | score-defined |
| `derived` | predicate | 2 | `content -> content` | stable | derived-stale |
| `derived_from` | predicate | 2 | `id -> id` | stable | derived-from |
| `derived_value` | function | 2 | `content -> content -> content` | stable | derived-value |
| `dup` | predicate | 2 | `id -> id` | stable | duplicate-plate |
| `ebb.record` | function | 4 | `id -> id -> content -> prop -> content` | stable | receipt |
| `effects` | function | 1 | `id -> set content` | stable | effects |
| `entries` | function | 1 | `id -> set content` | stable | locator-entries |
| `hidden` | predicate | 1 | `id` | stable | hidden-edge |
| `idempotent` | predicate | 1 | `id` | stable | idempotence |
| `in_catalog` | predicate | 1 | `content` | stable | in-catalog |
| `in_exec_face` | predicate | 1 | `content` | stable | in-exec-face |
| `kind_of` | function | 1 | `content -> set content` | stable | section-kind |
| `lossless_tried` | predicate | 1 | `id` | stable | lossless-tried |
| `merge` | predicate | 2 | `id -> id` | stable | plate-merge |
| `min_ratio` | function | 1 | `id -> count` | stable | min-ratio |
| `must_review` | predicate | 1 | `content` | stable | must-review |
| `next_state` | function | 1 | `id -> state` | stable | next-state |
| `open` | function | 1 | `id -> content` | stable | open-event |
| `path_stopped` | predicate | 1 | `content` | stable | path-stopped |
| `plate_at` | function | 2 | — | **proposed** | — |
| `ran_checks` | function | 1 | `id -> set content` | stable | ran-checks |
| `rec_triple` | function | 1 | `content -> prod id (prod content content)` | stable | rec-triple |
| `recorded` | predicate | 3 | `id -> time -> content` | stable | recorded |
| `render` | function | 1 | `id -> content` | stable | render |
| `repair` | predicate | 1 | `content` | stable | pair-repair |
| `repo.commit` | predicate | 1 | `id` | stable | repo-commit |
| `same_result_count` | function | 1 | `id -> count` | stable | same-result-count |
| `score` | function | 1 | `id -> count` | stable | judge-score |
| `selected` | predicate | 2 | `content -> time` | stable | selected |
| `shared` | function | 2 | `id -> id -> set content` | stable | shared-sections |
| `signoff.packet` | function | 1 | `id -> content` | stable | signoff-packet |
| `silent` | predicate | 1 | `time` | stable | silent |
| `stall_threshold` | function | 1 | `id -> count` | stable | stall-threshold |
| `stored` | predicate | 1 | `id` | stable | stored |
| `subj` | function | 1 | `content -> content` | stable | subject |
| `subtasks` | function | 1 | `id -> set id` | stable | subtasks |
| `summary` | predicate | 1 | `content` | stable | summary |
| `tide.run` | function | 1 | `id -> content` | stable | tide-run |
| `untrusted` | predicate | 1 | `evidence` | stable | untrusted |
| `why` | function | 1 | `content -> content` | stable | eviction-why |

### 跨片接口：这几处是「我定了、但对面片可能另有说法」的接缝

合并时若另一片把下列同名对象定成别的种类，对应书会「类型对不上」而留 fallback；
届时按「谁更贴原文」二选一即可，**不是本片的错误**，但值得先对表：

| 本片选择 | 依赖的对端（另片） | 依据 |
|---|---|---|
| `G_orch`／`G_prov : set id` | `G`、`G_imp`、`cycle`、`dag`、`closure`、`witnessed` | `edge : set id -> set id`、`D : set id` 的图元素口径 |
| `stored : id`（`Registry` 元素） | `Registry : ?`（slice 4） | 与 `D`／`I` 同取 `set id`；若对面定 `set claim`，`NPL-14`／`AUD-05` 会留 fallback |
| `kind_of : content -> set content` | `unit_budget`（slice 3）、`declared : set content`（既有） | 被既有 `declared` 逼成集合；`unit_budget` 须吃 `set content` 才一致 |
| `score`／`min_ratio : id -> count` | `judged`／`total`（slice 4） | 两处注文写「计数／总数」，`/` 走整数链；若对面定 `real`，`AGT-40` 留 fallback |
| `Tide`／`tide.run : id -> content` | `commit`／`rollback`／`full`（slice 4） | `object_state : content -> state` 逼返回值 `content`；`x` 取 `id` 与潮内对象口径一致 |
| `next_state : id -> state` | `call_state`（slice 2）、`transition`／`legal_edge` | 状态取 `state`（同 `lease.*`／`intent.C` 的态口径） |
| `ebb.record` 第 4 实参 `prop` | `accept`（slice 2，谓词） | 第 18 种类 `prop` 的落点；`accept(u)` 是命题 |
| `rec_triple : content -> prod id (prod content content)` | `wo.batches`（slice 3）、`output`（slice 2） | 三元组「批次 id／命令 content／输出 content」，与 `idem` 的三格同形 |

另外两处**不是本片能解**的书内冲突（合并后仍会 fallback，非类型漏填）：

- `NPL-01`／`NPL-02`／`NPL-04`：`i` 同时被 `sig : id -> …`（要 `id`）与 `spec : claim -> …`
  （要 `claim`）约束，`id ≠ claim`。这是模型书里的同名两用，需拆名或改式形。
- `AGT-15`：见 §三。

---

## 六、对表：只动了本片，没碰别人

用 `git show f96a334:core/law/signature.toml` 与 HEAD 解析对表：

```
symbols changed: 53
non type/status/term changes: []
changed but outside slice1: []
in slice1 but unchanged: ['declared_risk', 'plate_at']
```

即：**改动 53 个、全在 `slice1.txt` 内、字段只动 `type`／`status`／`term`**；
两个 `proposed` 一字节未动；`sorts.toml`、模型书、`py/`、`py/witness/` 零改动。
`terms.toml` 只有追加（无删改既有词条）。

---

## 七、提交与核签

四笔细粒度提交（每笔 13～14 个符号，前缀照仓规）：

| 提交 | 内容 | 符号数 | 证据包 |
|---|---|---|---|
| `bed4201` | 1/4 图族／上下文／编排首段 | 13（+1 proposed） | `ph:7839bf8540a949d6` |
| `94e1748` | 2/4 推导／账本／上下文中段 | 14 | `ph:ae37178be8efc77a` |
| `8915a18` | 3/4 上下文／铭牌／调用态段 | 13（+1 proposed） | `ph:e96409ae4a5a2e4f` |
| `e7499dc` | 4/4 判分／选择／共享／可信段 | 13 | `ph:9a5d790e44ecc35f` |
| `df6ed7f` | AGENTS 重渲（补记 s3 报告，生成物） | — | — |
| `7ef8203` | 本报告 | — | — |
| `8b64567` | AGENTS 重渲（补记本报告，生成物） | — | — |

核签全部为内容类代签：`tier=E1`、`disposition=evidence`、授权
`m:b52f906d5e9018e0`（principal `moc` → delegate `d`），用次 6→10/500；
证据包七件逐笔现算全过（witness 双向／derive 反例／lean 语义降级 39≤39／身份波空／
语义差异逐条／expected-false／无删除不要求潮汐闭合）。落账 `core/law/signoffs.ndjson` 四行。

### 生成物说明（诚实账）

- **`generated/lean/*.lean` 未提交**：本轨授权「只改签名表与词册」，且四片并行改生成面会撞车；
  生成面留给合并时统一重渲（与 S3 拆名批「生成面另笔重渲」同规）。工作树里跑验收会重写这些
  文件（未提交），交付前已 `git checkout -- generated/` 复位。
- **`AGENTS.md` 提交了**：`guide --check` 报「AGENTS 陈旧」（根因是上一批 s3 报告未随渲，
  非本片内容），按生成物规矩重渲一笔提交。
- **`docs/HANDBOOK.md` 由 pre-commit 钩子自动随渲并收入四笔提交**（钩子的自愈行为，零手改）。

---

## 八、总门禁与收口闸

### 1) 全量门（用户令：只跑一次）

在 `e7499dc`（全量提交后、AGENTS 重渲前）用全量面跑了一次
`env PYTHONPATH=py PATH="$HOME/.elan/bin:$HOME/.cargo/bin:$PATH" python3 py/gates.py`：

```
  28 道门：25/28 绿
  [FAIL] 证书    ← mathlib 未装配（lean/analysis/.lake/packages/mathlib 不在）→ CONV-01/CONV-07 env_missing
  [FAIL] 自报    ← AGENTS.md 陈旧（上一批 s3 报告未随渲；已随 df6ed7f 修正，复跑 guide --check 绿）
  [FAIL] 执法登记 ← 门禁台账最新行 commit 4efb8d8 ≠ HEAD e7499dc（跨分支共享账；本跑已为本 HEAD 落行，
                    按门自身提示「在 HEAD 干净树上重跑」即绿）
```

三条红逐条定性：

1. **证书 = 环境缺件，非判据红**。本工作树没装 mathlib（需要联网 `lake` 拉包），
   与本次补类型无关；数学分析档证书在本机一律 env_missing。
2. **自报 = 生成物陈旧，已修**。`df6ed7f` 重渲后 `guide --check` 复跑绿：
   `status ok｜四查＋负例五型`。
3. **执法登记 = 自指新鲜度**。台账要求「最新行 commit == HEAD ∧ dirty=false」，而 gates
   是**跑完才落行**，所以新 HEAD 上第一跑必红、第二跑才绿；四片并行还会互相覆盖「最新行」。
   本跑已为本 HEAD 落一行，合并时点按仓规复跑即绿。

**结论**：本次补类型没有引入任何门禁红；三条红都与本片内容无关（两条环境/生成物、一条自指时序）。

### 2) 收口闸（`taskbook close --base master`，只核验不合并）

在 `8b64567` 上跑 `python3 py/taskbook.py close --branch law/types-cov1 --base master`：

```
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件
  ✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名
  ✗ gates 两趟对照——第二趟比基线多红：证书（基线来源：台账最近一行 commit=d57bb96b）
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「chore」＋批号描述在位＋主题行合固定模板
  ── 合计：3/5 项红（close 只核验，不合并）
```

逐条：

1. **两条考题红 = 批次形态使然**。本片是「补类型」数据面施工，不新增可跑考题件
   （考题在 `runtime/tests/`，本轨授权禁改工具与测试）；这两项对纯法源补类型批本就不适用。
2. **gates 两趟对照 = 仅差环境**。基线（他分支台账行 `d57bb96b`）红面 `[聊天口, 执法登记]`；
   本片第二趟红面 `[证书, 执法登记]`——`执法登记`两边都有，`聊天口`已绿，**唯一新增是
   `证书`（mathlib 未装配）**，与补类型无关。
3. **补笔与提交前缀两项绿**，说明 AGENTS／handbook 已随渲、末笔提交合仓规模板。

---

## 九、遗留与交接口径

1. **四本书翻书要等四片合并**：本片已让 6 条公式可单独定型，但整本仍被另片的未类型符号
   或书内固有冲突卡住。合并后按 §五的接缝表对一次，能把 `context`／`tide-transaction`／
   `agent-runtime`／`nameplate-registry` 里能翻的翻掉。
2. **`declared_risk`／`plate_at` 的根因在模型书**（`AGT-15` 一词两义），要消必须拆名或改式形，
   属另一轨（与 P5-A 病灶同族），本片不越权。
3. **`NPL-01/02/04` 的 `id vs claim` 冲突**同理，不是类型漏填。
4. **合并对表清单**：§五末的八条跨片接缝是合并时最可能「类型对不上」的地方，优先看。
