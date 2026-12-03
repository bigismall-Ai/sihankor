# 类型覆盖率分片 4 施工报告（worktree：sihankor-wt-cov4／分支：law/types-cov4／基底：master f96a334）

## 一、结论先行（给不看细节的人）

1. **本片 52 个符号：43 条填了类型并提 stable，9 条判不出、按纪律留 proposed 并逐条点名**（§三）。
2. **面板：`lean_sketch --all --semantic` 14 本绿、降级 39 → 39（不升）**；`symbols` 绿、`arity_conflict` 0；`derive_check` 195 边、红 0、判不了 0。
3. **本片单独不降降级**：四本书（agent-runtime／context／nameplate-registry／tide-transaction）要整册全部符号有类型才转真类型，分片只覆盖其中一段——**整册收益要等四片合并**。验收线是「≤39 不上升」，已守住。
4. 已定类型符号 331 → **374**（+43）；词册 145 → **179**（+34 条，每条带公开谱系锚点）。
5. 核签：证据包七件全过、missing 空；包 `ph:540b39c5ca080b69`，代签者 `d`，授权 `m:b52f906d5e9018e0`，用次 **7/500**；`signoff.py check` **141/141 绿**。
6. `gates.py` 跑一次：**25/28 绿**；三红（证书／自报／执法登记）在未改动的基底 f96a334 上同样三红——**非本片引入**（§五）。

---

## 二、做了什么

只动 `core/law/signature.toml`（type／term／status，另给 9 条判不出的符号补一行「类型待裁」说明）与 `core/law/terms.toml`（补 34 条）。
模型书、工具、`sorts.toml`、`py/witness/` 一字未碰。

类型口径沿用 P5-A／T5 的既有判读：实体＝`id` 或 `content`（谁被谁的函数要，就按那个函数定）、
集合＝`set X`、计数＝`count`、轮次＝`count`（sorts 明写「轮数」归 count）、状态＝`state`、判值＝`verdict`、
证据＝`evidence`、0 元派生量＝`content`。

按功能分四笔提交（每笔 9～15 个符号）＋一笔词册：

| 提交 | 范围 | 条数 |
|---|---|---|
| `278df19` | 词册补 34 条 | 34 词条 |
| `75ac959` | C1 agent-runtime 组（含跨册 ref／spent） | 15 |
| `b563f6c` | C2 context 组 | 14 |
| `9923bc9` | C3 evolution／nameplate 组 | 9 |
| `a0f7163` | C4 tide 组 | 14 |

---

## 三、9 条留 proposed 的符号与理由（不许硬套）

| 符号 | 卡在哪 |
|---|---|
| `ebb.all`、`flow.all` | 它们是账本记录集（账本 `L : set content`），而既有 `count : set claim → count` 只吃 `set claim`；`count(ebb.all)`／`count(flow.all)` 与「记录是 content」二读冲突，无种类升降档。 |
| `edge.all` | P5-A 病灶 L3：图的全边 vs 计划的全步，代码查无调用点、无法消歧；另叠上同一条 `count` 冲突。 |
| `impls` | `count(impls(w))` 逼 `set claim`，而实现者是代理（`content`）；同样是 `count` 单态造成的硬冲突。 |
| `judged` | `judged(b)/total(b) ≥ min_ratio(b)` 的除数与比例口径未定：`judged` 是计数，比例侧像 `real`，两条数轴无自动升降档。 |
| `match` | `query` 的实参被既有 `resolvable : set claim → Prop` 与「查询是对象」的自然读法夹住，跨片未定。 |
| `ref` | 跨册两读：AGT-13 吃整份上下文（`set content`），CTX-16 吃单个小节（`content`），一个符号给不了两种实参。 |
| `stalled` | 窗口 `t` 按计数（窗口序号）／时刻（时长）／对象（窗口名）三读都说得通，跨片未定。 |
| `zero_action` | 0 元谓词本身就是命题，工具口径要求 `type` 字段必须留空；而 `stable` 门要求 type 非空——两者互斥，只能留 proposed。 |

这 9 条在符号表 note 里各补了一句「类型待裁：<理由>」，下批不必重新推。

---

## 四、验收（真实输出）

### 4.1 `lean_sketch --all --semantic`

```
  [SELFTEST] 通过：坏式三条被杀、好式（∈／⊆／Σ／∪／有界量词）Lean 真接受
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
  共 14 本：绿 14、红 0
语义档：开｜种类 18｜已定类型符号 374｜未定类型符号 209
degraded = 39（改前 39）
```

### 4.2 `py/symbols.py`

```
{"tool": "symbols", "status": "ok", "detail": {"formulas": 255, "symbols": 541,
 "rows": 583, "variables": 134, "missing_in_table": [],
 "arity_conflict": 0, "double_read": 0, "problems": []}}
```

### 4.3 `py/derive_check.py`

```
{"tool": "derive-check", "status": "ok",
 "detail": {"edges": 195, "red": 0, "yellow_decided": 195,
            "yellow_undetermined": 0, "counterexamples": []}}
```

### 4.4 `py/terms.py`

```
{"tool": "terms", "status": "ok",
 "detail": {"terms": 179, "claim_terms": 66, "enrolled": 66, "problems": []}}
```

---

## 五、`gates.py` 一次（原样）与基线对照

未做补笔前在 HEAD 上跑一次：

```
28 道门：25/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书", "自报", "执法登记"]}}
```

「自报」是因为本批新增了 `REPORT-cov4.md`、AGENTS 地图还没重渲；按 close 的补笔要求跑
`py/guide.py --agents` 后已提交（AGENTS 只多一行报告文件名）。补笔后又跑一次：

```
28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书", "执法登记"]}}
```

为归因，另把未改动的基底 `f96a334` 单独 check-out 到临时 worktree 跑同一命令：

```
28 道门：25/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书", "自报", "执法登记"]}}
```

**本片没有新增红门，还顺手把「自报」补绿了（25/28 → 26/28）。**
剩两红的性质：「证书」是环境缺件（CONV-07／CONV-01 的 Lean 证明环境不在本机，输出行本身仍是 ✅）；
「执法登记」是 S2 之后的已知自锁——跑门会把语义生成物按旧骨架重渲、`git status` 变脏，
门就判 `dirty=true`（基底台账行 `d57bb96b` 也是 `dirty=true`），与本批改动无关。

---

## 六、核签（内容类 E1 代签）

- 证据包：`generated/model/signoff-evidence-packets/cov4-types.json`，包哈希 **`ph:540b39c5ca080b69`**。
- 七件全过、`missing` 空：见证双向（62 条受影响公式，正反例齐全且全跑绿）／推导反例（波及 85 边、红 0）／
  语义档（降级 39，不增）／身份波（无身份变更）／语义差（逐字段 77 条）／期望假（73 条）／潮汐闭合（本批无删除，不要求）。
- 命令（原样）：
  ```
  env PYTHONPATH=py python3 py/signoff.py sign ph:540b39c5ca080b69 \
    --delegate m:b52f906d5e9018e0 --actor d \
    --reason "分片4 补类型：降级 39→39（不升；整册收益待四片合并），43 条 stable／9 条留 proposed"
  ```
- 落账 `delegated_signed`（tier E1，disposition=evidence，用次 **7/500**，prev `ph:67635593…`）。
- `env PYTHONPATH=py python3 py/signoff.py check` → **141/141 项通过**，台账零红。

---

## 七、给另外三片的对齐项（跨片耦合，请勿各填各的）

1. **轮次 `t` 一律 `count`**（`sorts.toml` 明写「轮数」归 count）。本片 `turn_at`、`checkpoint`、`spent`、
   `intent` 的第二参都按 count；`ctx`／`ctx_version`／`turn_no`／`cold_face`／`selected`／`dropped` 等
   在别的片，请对齐成 count，否则合并后这几册仍会因一处口径不一判不了。
2. **`G : set id`，闭包元素是 `id`**（`out : id → content` 逼出来的：`p ∈ closure(G, x)` 且 `out(p)` ⇒ `p : id`）。
   本片 `acyclic : set id → Prop`、`closure : set id → id → set id`；`G` 本体在分片 3，**必须与分片 3 同口径**。
   `edge.all` 因 P5-A 病灶 L3（图边 vs 计划步）留 proposed，等病灶裁定。
3. **`count`／`size` 的既有单态**（`count : set claim → count`、`size : set content → count`）是本片 4 条留
   proposed 的根因（`ebb.all`／`flow.all`／`edge.all`／`impls`）。若要收掉，需另批把 `count` 泛化或加多态；
   不要在本片硬把账本记录谎报成 claim。
4. `legal_edge` 按 `state → state` 填；依赖分片 2 的 `call_state`／`next_state` 也取 `state`。
5. `section : content → set content → prop`（`ctx : set content`、`tokens(s) : content` 逼出）；
   `read_span` 与分片 3 的 `logged_span` 同取三段 `content`（见证夹具里 span 就是 `"10-20"` 这样的文本）。
6. nameplate 册本身有一处既有跨符号冲突（`sig : id → …` vs `spec : claim → …`），本片 `human`／`needs_human`
   按 `id` 填是语义正解，但 NPL-13 仍会被 `spec(claim)` 卡住——整册类型化的前提是先处理这处旧口径。

---

## 八、交付清单

```
278df19 feat(law): 词册补 34 条（类型覆盖率分片4 的类型落点）
75ac959 feat(law): 分片4 补类型 C1——agent-runtime 组 15 条（含跨册 ref/spent）
b563f6c feat(law): 分片4 补类型 C2——context 组 14 条
9923bc9 feat(law): 分片4 补类型 C3——evolution/nameplate 组 9 条
a0f7163 feat(law): 分片4 补类型 C4——tide 组 14 条
bf5afb6 chore(law): 分片4 生成面重渲＋E1 代签入账（ph:540b39c5ca080b69）＋施工报告
edba6e4 docs: cov4 分片4 施工报告＋补笔重渲（AGENTS 收 REPORT-cov4）
b68bac9 chore: cov4 执法候选面重渲（分片4 类型落点）
（本笔）docs: cov4 分片4 报告补 final gates／close 读数
```

未 merge；close 用 `--base master`。

---

## 九、收口 close（`--base master`，原样）

```
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-cov4（分支 当前／基线 master）
基线红名单来源：台账最近一行（commit=d57bb96b）（2 道红）
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件
  ✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名（test_*.py）
  ✗ gates 两趟对照（第二趟不劣于基线红名单）——第二趟比基线多红：证书
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「chore」＋批号描述在位＋主题行合固定模板
── 合计：3/5 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "reject", "detail": {"failed": 3, "baseline": ["聊天口", "执法登记"], "baseline_source": "台账最近一行（commit=d57bb96b）"}}
```

三红的性质：

1. **考题两红是结构性的**：本片只碰法源字典，按令不碰 `runtime/` 与 `experiments/rigs/**/test_*.py`，
   分支自然没有考题件——这是 close 对所有「只改法源」批的固定红，不是遗漏。
2. **gates 对照**：基线台账行是 `d57bb96b`（旧环境，红「聊天口」）；本机实跑红「证书／执法登记」。
   两边共有的只有「执法登记」，多出的一项是环境缺件「证书」——和基底 `f96a334` 上的红一致。
   台账最新行也被本轮的跑门更新过，但 S2 后台账落 SQLite、跑门自身会把生成面重渲成 dirty，
   拿不到 `dirty=false` 的新行（基底行同样是 `dirty=true`），故这一红在本约束下无法消掉。
