# I1 轮次／图／账本口径批报告（worktree `i1-turn`）

> 工作树 `sihankor-wt-i1-turn`｜分支 `law/turn-as-count`｜租约 `ls-0ef47bd2d50bfe84`｜基底 `master@56c011e`
> 范围：`core/law/signature.toml`（符号 type）＋`core/mathematical-model/{layer-boundary,tide-transaction}.toml`（两条条文）
> ＋`core/law/terms.toml`（新词条）＋`core/law/rebases/i1-turn-graph-ledger.toml`（身份波申报）
> ＋`core/law/layer-boundary-loading.toml`（ONT-02 符号面随条文）
> ＋`runtime/tests/test_i1_turn_graph_ledger.py`（口径钉面考题 11 例）
> ＋`py/witness/**`（夹具随条文改）＋`generated/**`（随批重渲）。

---

## 〇、结论先行（给不看前情的人）

1. **为什么开始**：主编排把「I1 轮次／图／账本」三条口径按语义推导定死——①轮次 `t`＝第几轮＝`count`（`id` 只留给轮次对象本身、`time` 只给真正的时刻）；②图 `edge : id -> id`（一条边连两个节点）；③账本 `L0/L1 : set content`，`hash(L0)` 改 `hash(serialize(L0))` 且新立 `serialize : set content -> content`。本批只照做，不改口径。
2. **干了什么**：先 `grep`／AST 枚举每个波及符号的全部调用点（不靠抄名单——实际多抓出 `responded_tokens`、`stable_prefix`、`stall_threshold` 三个名单外符号）；每组改完跑三道门（Lean 语义档／推导／见证；另跑符号门、词册门）；条文两处（ONT-02、THM-03）按内容类逐条申报旧→新身份。
3. **结果**：**Lean 14 本全绿（基线 13 绿 1 红）**；**降级 34 → 30**（只降不升）；**未定类型公式 23 → 17**；推导 195 边红 0、判不了 0；见证 728/728；符号门 arity 0；词册 285 条在册；真机运行时 46/46；总门禁 **26/28**（两红＝证书 mathlib 环境缺件、执法登记台账锚点，均非本批引入）；`taskbook close` 七项 `failed: 0`。代签已落 `delegated_signed`（证据包七件全过）。
4. **一处范围外最小修复（如实报）**：基线自带 `AGT-17` Lean 红（等号位 `id` 对 `content` 不触发 coercion）。为过「14 本绿」这条验收，把 `wo.snap` 返回类型 `content → id`（快照是可被引用的工单对象，与 `wo(s) : id` 等号对齐）。这是签名层最小改动，不动 `py/` 引擎。

---

## 一、`grep` 枚举（先枚举、后改）

```
$ grep -rn '"time"\|"id -> id"' core/law/signature.toml
$ python3 <AST 遍历>  # 列出 agent-runtime／context／intent 三书里以 t／tp 为实参的全部调用点
```

AST 枚举结果（符号＋参数位＋出现公式）：`ctx@1`、`sections@1`、`ctx_version@1`、`spent@1`、`turn_at@1`、`turn_no@1`、
`ctx_recorded@1`、`changed@1`、`selected@1`、`dropped@1`、`payload@1`、`payload_hash@1`、`recorded@1`、`cold_face@1`、
`query@1`、`handoff@2`、`call_in_turn@0`、`result_in_turn@0`、`calls_in_turn@1`、`last_progress@1`、`advanced@1`、`silent@0`、
`nudged_window@0`、`stalled@1`、`intent.P_post@0`／`P_pred@0`／`P_s@0`／`P_upd@0`／`Z@0`／`log_odds@0`；
名单外实抓：`responded_tokens@1`（AGT-14）、`stable_prefix@1`（CTX-25）、`stall_threshold`（AGT-36 比较位，须与 `last_progress` 的 time 同种）。
反向核对：`gate_bound@0`／`in_exec_face@0`／`must_review@0`／`review_gate@0` 里的 `t` 是 `∀ t ∈ artifact_types` 的**产物类型**，不是轮次，未改。

---

## 二、逐符号改前／改后／波及公式

### ① 轮次一组（`t`＝count）

| 符号 | 改前 | 改后 | 波及公式 |
|---|---|---|---|
| `ctx` | `id -> id -> set content` | `id -> count -> set content` | AGT-13/14、CTX-01/02/04/07/10/12/14/25/26/27 |
| `sections` | `id -> id -> set content` | `id -> count -> set content` | CTX-01 |
| `ctx_version` | `id -> id -> content` | `id -> count -> content` | AGT-04、CTX-04 |
| `spent` | `id -> id -> count` | `id -> count -> count` | AGT-06/14、CTX-10 |
| `turn_at` | `id -> id` | `id -> count` | AGT-04 |
| `turn_no` | `id -> id -> count` | `id -> count -> count` | CTX-24 |
| `ctx_recorded` | `id -> time` | `id -> count` | AGT-13 |
| `changed` | `content -> time` | `content -> count` | CTX-12 |
| `selected` | `content -> time` | `content -> count` | CTX-05/11/15/28 |
| `dropped` | `content -> time` | `content -> count` | CTX-03、CTX-23、CTX-23-full |
| `payload` | `id -> time -> content` | `id -> count -> content` | CTX-17 |
| `payload_hash` | `id -> time -> content` | `id -> count -> content` | CTX-17 |
| `recorded` | `id -> time -> content` | `id -> count -> content` | CTX-17 |
| `cold_face` | `id -> time -> set content` | `id -> count -> set content` | CTX-24 |
| `query` | `set claim -> time` | `set claim -> count` | CTX-05 |
| `handoff` | `id -> id -> id` | `id -> id -> count` | CTX-07/13 |
| `call_in_turn` | `id -> id` | `count -> id` | AGT-35 |
| `result_in_turn` | `id -> id` | `count -> id` | AGT-35 |
| `calls_in_turn` | `id -> id -> count` | `id -> count -> count` | AGT-39 |
| `responded_tokens` | `id -> id -> count` | `id -> count -> count` | AGT-14 |
| `stable_prefix` | `id -> id -> set content` | `id -> count -> set content` | CTX-25 |
| `last_progress` | `id -> id -> time` | `id -> count -> time` | AGT-36（**返回值仍 time**，按口径不动） |
| `advanced` | `content -> time` | `content -> count` | AGT-23/36 |
| `silent` | `time` | `count` | AGT-23/24 |
| `nudged_window` | `time` | `count` | AGT-24 |
| `stalled` | `（空）` | `id -> count -> time` | AGT-36（第 2 参轮次 count；第 3 参 `k` 是时刻，与 `last_progress` 的 time 相减） |
| `stall_threshold` | `id -> count` | `id -> time` | AGT-36（阈值是时长，与被减出的 time 同种） |
| `intent.P_post` | `time -> id -> state -> real` | `count -> id -> state -> real` | INT-09/12/16 |
| `intent.P_pred` | `time -> id -> state -> real` | `count -> id -> state -> real` | INT-09/10/11 |
| `intent.P_s` | `time -> state -> real` | `count -> state -> real` | INT-15/16 |
| `intent.P_upd` | `time -> id -> state -> real` | `count -> id -> state -> real` | INT-11/12 |
| `intent.Z` | `time -> real` | `count -> real` | INT-10/11 |
| `intent.log_odds` | `time -> state -> state -> real` | `count -> state -> state -> real` | INT-15 |

**不动**：`now`／`due`／`watch_fire`／`new_fact`／`lesion`／`measure`／`V`／`age`／`decay`／`sealed_at`／`deadline`
（这些书里的 `t` 是真正的时刻／时长，按口径留 `time`）；`checkpoint`／`intent`／`ctx_tokens` 本就是 `count`，未改。

### ② 图一组

| 符号／条文 | 改前 | 改后 | 波及公式 |
|---|---|---|---|
| `edge` | `set id -> set id` | `id -> id` | ONT-02、GRA-06（GRA-06 由「判不了」转可定型） |
| `ONT-02` 表达式 | `imports(d) ⊆ I ∧ ¬edge(D, D)` | `imports(d) ⊆ I ∧ ¬∃ x . ∃ y . (x ∈ D ∧ y ∈ D ∧ edge(x, y))` | 本条（身份变，已申报）；调用侧随新签名改 |

### ③ 账本一组

| 符号／条文 | 改前 | 改后 | 波及公式 |
|---|---|---|---|
| `L0`／`L1` | `content` | `set content` | THM-03、AUD-06（AUD-06 由「判不了」转可定型） |
| `serialize`（新立） | — | `set content -> content` | THM-03 |
| `THM-03` 表达式 | `hash(L1) = hash(L0)` | `hash(serialize(L1)) = hash(serialize(L0))` | 本条（身份变，已申报）；RT-05 随上游 |

### ④ 范围外最小修复（为清基线红，如实报）

| 符号 | 改前 | 改后 | 波及公式 |
|---|---|---|---|
| `wo.snap` | `set claim -> content` | `set claim -> id` | AGT-17（基线 `agent-runtime.lean` 唯一 Lean 红，等号位 id/content 不触发 coercion） |

---

## 三、连带身份波与申报（`core/law/rebases/i1-turn-graph-ledger.toml`）

| 公式 | 旧身份 | 新身份 | 原因 |
|---|---|---|---|
| ONT-02 | `si:eef3cb30e6df978b` | `si:4ee179c996242bfd` | 条文改（edge 签名调整调用侧） |
| THM-03 | `si:0ebbb9fd3af9e046` | `si:67855f8cf2717be7` | 条文改（serialize） |
| RT-05 | `si:8c7e0dbee6e5ec81` | `si:15c6625bf745ffc6` | 上游 THM-03 身份变，随 derived_from 派生；本条语句未改 |

`identities.tsv` 已重算并提交；`rust-identities.tsv` 重产与 Python 面逐字节零差。

---

## 四、验收读数（原样）

### 4-1 Lean 语义档（`python3 py/lean_sketch.py --all --semantic`）

```
  [PASS] agent-runtime｜公式 43｜降级 11｜语义 fallback｜exit 0
  [PASS] anchor-algebra｜公式 9｜降级 0｜语义 typed｜exit 0
  [PASS] blobstore｜公式 5｜降级 0｜语义 typed｜exit 0
  [PASS] context｜公式 29｜降级 11｜语义 fallback｜exit 0
  [PASS] evidence｜公式 5｜降级 0｜语义 typed｜exit 0
  [PASS] evolution-control｜公式 8｜降级 0｜语义 typed｜exit 0
  [PASS] intent｜公式 27｜降级 0｜语义 typed｜exit 0
  [PASS] layer-boundary｜公式 25｜降级 0｜语义 typed｜exit 0
  [PASS] lease｜公式 14｜降级 0｜语义 typed｜exit 0
  [PASS] memory｜公式 15｜降级 0｜语义 typed｜exit 0
  [PASS] nameplate-registry｜公式 18｜降级 1｜语义 fallback｜exit 0
  [PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed｜exit 0
  [PASS] session-convergence｜公式 7｜降级 0｜语义 typed｜exit 0
  [PASS] tide-transaction｜公式 38｜降级 7｜语义 fallback｜exit 0
  共 14 本：绿 14、红 0
  "degraded": 30
```

逐本「整册 fallback 定不了类型」条数（改前 → 改后）：

| 书 | 改前 | 改后 |
|---|---:|---:|
| agent-runtime | 6 | 5 |
| context | 8 | 5 |
| nameplate-registry | 6 | 6 |
| tide-transaction | 3 | 1 |
| **合计** | **23** | **17** |

剩余 17 条的成分（均与本批口径无关，属既有类型债）：`declared_effect` 无类型（AGT-15）、
`ev`／`count`／`declared`／`spec` 等参数种类对不上（AGT-19/27、CTX-14、NPL 六条、THM-01）、
`resolvable` 吃 `ref` 而签 `set claim`（AGT-13）、`invoked` 实参 content/id（AGT-21）、
`unit_budget`/`evidence_req`/`hits`/`stable` 等（CTX-16/18/19/20）。

### 4-2 推导门（`python3 py/derive_check.py`）

```
{"tool": "derive-check", "status": "ok", "detail": {"edges": 195, "mode": "strict",
 "red": 0, "yellow_decided": 195, "yellow_undetermined": 0, "books": 14, ...}}
```

### 4-3 见证门（`python3 py/witness.py`）

```
  夹具 699 条，728/728 项通过｜公式源：mathematical-model／witness
{"tool": "witness", "status": "ok", "detail": {"cases": 699, "failed": []}}
```

### 4-4 符号门（`python3 py/symbols.py`）

```
{"tool": "symbols", "status": "ok", "detail": {"formulas": 255, "symbols": 544,
 "rows": 586, "missing_in_table": [], "arity_conflict": 0, "double_read": 0, ...}}
```

### 4-5 词册门（`python3 py/terms.py`）

```
  词条 285｜断言用词 66/66 在册
{"tool": "terms", "status": "ok", ...}
```

### 4-6 内核对表（`python3 py/kernel_check.py`）

```
  内核对表：255 条身份逐行一致=True｜cargo test 全绿=True｜新鲜度=True
```

### 4-7 总门禁（`python3 py/gates.py` 一次）

```
  [FAIL] 证书  ← 12 张证书 10 绿；红 2 张＝CONV-01／CONV-07（mathlib 包未装配，env_missing，非证明失败）
  [FAIL] 执法登记  ← 门禁台账最近一行 commit 82ce2497 ≠ HEAD（台账只在上一处全绿跑时写过行）
  …（其余 26 道 PASS）
  28 道门：26/28 绿
```

两红均非本批引入：`证书` 是 mathlib 环境缺件（干净 master 同红）；
`执法登记` 依赖「台账最近一行＝HEAD 且全绿」，与 证书 红成链。
**脱红对照**：`py/taskbook.py close --base master` 两趟对照以参数件声明基线 `["证书","执法登记"]`，
第二趟 Δ=0（不劣于基线），七项检查 `failed: 0`。

### 4-8 收口闸（`python3 py/taskbook.py close --worktree . --branch law/turn-as-count --base master --baseline <件>`）

```
commits           ok   4 笔提交；考题件：runtime/tests/test_i1_turn_graph_ledger.py
exam_run          ok   考题实跑绿：test_i1_turn_graph_ledger:绿
gates_compare     ok   第二趟不劣于第一趟（Δ=0 ≤ 带值 1；红 2 道：证书、执法登记）
supplement        ok   重渲 diff 空＋handbook --check 绿
commit_prefix     ok   前缀「feat」＋批号描述在位＋主题行合固定模板
"failed": 0
```

### 4-9 真机运行时（`python3 py/runtime_tests.py`）

```
  46 件钉面：46/46 绿
```

（首跑 44/46：ONT-02 补了 `x`/`y` 量词后，`core/law/layer-boundary-loading.toml`
的符号面对表必须同步；补 `x`、`y` 两字后两件转绿。）

---

## 五、签核（内容类走代签）

- 证据包：`ph:e3589b8a3bd04965`（证据摘要 `ed:28537649e8229162`），七件全过：
  `witness_bidirectional`／`derive_counterexample`／`lean_semantic`（degrade 30）／`identity_wave`（3 条全申报）／
  `semantic_diff`（42 项）／`expected_false`／`tide_closure`（本批无删除，不要求）。
- 代签命令：
  ```
  env PYTHONPATH=py python3 py/signoff.py sign ph:e3589b8a3bd04965 \
    --delegate m:b52f906d5e9018e0 --actor d \
    --reason "I1 轮次/图/账本口径：轮次 t=count（29 符号）、edge:id->id、L0/L1:set content＋serialize（ONT-02/THM-03 条文改，RT-05 随上游）"
  ```
- 返回（原样摘要）：`已落 delegated_signed：ph:e3589b8a3bd04965｜代签者 d｜授权 m:b52f906d5e9018e0（principal moc）｜用次 14/500｜status=evidenced`。
- 证据包文件：`generated/model/signoff-evidence-packets/E1-i1-turn.json`。

---

## 六、边界与偏差（如实报）

1. **`wo.snap` 属范围外**：改它只为清基线既有的 AGT-17 Lean 红（验收要求「14 本绿」）。类型语义上说得通（快照是工单对象，返回引用），但不在 ①②③ 三条口径内，单独在此点名，供复核。
2. **未改 `py/`**：`AGT-17` 的根因是等号位不触发 coercion；本批用签名对齐绕过，不改引擎（引擎改动风险大、超出本轨授权）。
3. **夹具随条文改**：ONT-02 三个见证案例改为双量词全组合（4 条 edge 解释项），THM-03 两例改为 `serialize → hash`，两本整册模型（layer-boundary／roundtrip-closure／tide-transaction）同步补项；见证读数仍 728/728。
4. **`stall_threshold` 由 count 改 time**：不在编排点名名单内，是 AST 枚举抓出的连带项——`k - last_progress(...)` 两侧须同种，且口径规定 `last_progress` 返回值留 time，故阈值取时长。
5. **未 merge**：按纪律只提交到 `law/turn-as-count`，关闭走 `--base master`。
