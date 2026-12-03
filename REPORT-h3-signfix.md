# H3 签名修正报告（content↔id 乙类 17 条）

> 工作树 `sihankor-wt-h3-signfix`｜分支 `law/sign-fix`｜租约 `ls-fbcd8666500a7def`｜基底 `master@8abbcc3`
> 范围：只改 `core/law/signature.toml` 的 `type` 字段；模型书条文一字未动；`object_state` 未动（待泛型，已登记）。
> 依据：H2 分类报告（`REPORT-h2-classify.md` §四）乙类 16 符号＋两处顺手收紧。

---

## 〇、结论先行

1. **17 个符号逐条改完**（15 条正单＋`sections`／`evidence_req` 两处顺手收紧），**零回滚**。
2. **未定类型公式 54 → 43（净消 11 条、整条消 12 条）**；新增 1 条 `AGT-06`（`budget` 位 content 收 id）——**这是工单预告的「缺 H1 暂多红 1 条」，如实保留，未把 `spent` 改回原样**。
3. **总降级 39 → 39（未降）**：4 本 fallback 册没有任何一本公式清零，故没有一本转真类型。剩余卡点分两类——① H1 `id<:content`（甲类，另一支并行）；② G1 泛型（`invoked`／`spec`／`gate` 等未定类型符号，另线）。**本支单跑做不到「降级下降」**；在临时副本叠 H1 的未提交代码实测为 **36**（见 §五），说明降级下降的前提是 H1 先落。
4. 其余验收全绿：符号门 `arity_conflict 0`、推导 195 边红 0、见证 728/728、Lean 14 本绿红 0；门禁 26/28（两红为基线既有：证书＝mathlib 环境缺件、执法登记＝台账过旧）。

---

## 一、逐条改动与效果（按落单顺序，每条改完即跑探针）

| # | 符号 | 旧 → 新 | 本条效果（逐条现算） |
|---:|---|---|---|
| 1 | `start` | `content` → `id` | 消 AGT-01；AGT-17 换卡点（`wo` → `=` 两侧），总 54→53 |
| 2 | `spent` | `content -> count -> count` → `id -> id -> count` | 消 AGT-14、CTX-10；**新露 AGT-06**（`budget(a)` 要 content，缺 H1），总 52 |
| 3 | `handoff` | `content -> content -> time` → `id -> id -> id` | 消 CTX-07、CTX-13，总 50 |
| 4 | `turn_at` | `content -> count` → `id -> id` | 消 AGT-04，总 49 |
| 5 | `cancelled` | `content` → `id` | 消 AGT-08，总 48 |
| 6 | `rec_pair` | `content -> prod content content` → `content -> prod id content` | 暂未消（AGT-03 仍卡 `invoked` 未定类型），总 48 |
| 7 | `wo.sealed` | `claim` → `id` | 暂未消（AGT-17 余卡点 `=` 两侧，待 H1），总 48 |
| 8 | `wo.batches` | `content -> set content` → `id -> set content` | 消 AGT-18，总 47 |
| 9 | `completed` | `content` → `id` | 消 `wo` 卡点、换卡点（AGT-19 余 `claim vs set(evidence)`），总 47 |
| 10 | `wo.failed` | `content` → `id` | 消 AGT-20，总 46 |
| 11 | `pending_sign` | `id` → `content` | 暂未消（AGT-31 仍卡 `invoked` 未定类型），总 46 |
| 12 | `payload_hash` | `content -> time -> content` → `id -> time -> content` | 消 `payload` 首个卡点、换 `time vs id` 卡点（与 13 联改），总 46 |
| 13 | `payload` | `id -> id -> content` → `id -> time -> content` | 消 CTX-17，总 45 |
| 14 | `inline` | `content -> content` → `id -> content` | 消 `render` 卡点、换 `rejected` 卡点（缺 H1），总 45 |
| 15 | `catalog_read` | `content` → `id` | 消 NPL-16，总 44 |
| 16 | `sections` | `content -> time -> set content` → `id -> id -> set content` | 消 CTX-01，总 43 |
| 17 | `evidence_req` | `content -> set (set claim)` → `id -> set claim` | 消 CTX-18 的 `covers_read` 卡点、CTX-20 的 `evidence_req` 卡点；换 CTX-18／CTX-20 新卡点（`entries`／`hits` 侧），总数不变，总 43 |

**整条消掉的 12 条**：AGT-01、AGT-04、AGT-08、AGT-14、AGT-18、AGT-20、CTX-01、CTX-07、CTX-10、CTX-13、CTX-17、NPL-16。
**新多红 1 条**：AGT-06（缺 H1 的 `id→content` 收编，工单预告项，保留）。
**置换卡点（总数不变）**：AGT-17、AGT-19、CTX-18、CTX-19、CTX-20、CTX-22——残点均属 H1／泛型线，非本批签名写窄。

---

## 二、验收读数（原样）

### 2-1 Lean 语义档

```
  [PASS] agent-runtime｜公式 43｜降级 16｜语义 fallback｜395 行｜exit 0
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
  共 14 本：绿 14、红 0｜总耗时 2.9s
```

末行 JSON 关键读数：`"status": "ok"`、`"degraded": 39`、`"red": []`、`typed_books` 10 本、`fallback_books` 4 本。

### 2-2 逐本降级前后

| 书 | 改前降级 | 改后降级 | 未定量（改前→改后） |
|---|---:|---:|---|
| agent-runtime | 16 | 16 | 24 → 19 |
| context | 15 | 15 | 16 → 11 |
| nameplate-registry | 1 | 1 | 8 → 7 |
| tide-transaction | 7 | 7 | 6 → 6 |
| 其余 10 本（typed） | 0 | 0 | 0 → 0 |
| **合计** | **39** | **39** | **54 → 43** |

### 2-3 符号门／推导门／见证门

```
{"tool": "symbols", "status": "ok", ... "arity_conflict": 0 ...}
  [PASS] ... 与见证门同口径·全册 699 条夹具三值复算（不确定 0 条）
{"tool": "derive-check", "status": "ok", "detail": {"edges": 195, "red": 0, "yellow_decided": 195, "yellow_undetermined": 0}}
  夹具 699 条，728/728 项通过
{"tool": "witness", "status": "ok", "detail": {"cases": 699, "failed": []}}
```

---

## 三、总门禁（`py/gates.py` 只跑一次，原样）

```
  ...（26 项 PASS）
  [FAIL] 证书  ← ✅ 人签条目证据齐备（0 条欠账、0 条被证伪）
  [FAIL] 执法登记  ← 门禁台账过旧：最新行 commit 0b028c1e67cf ≠ HEAD 8abbcc3867cc——在 HEAD 干净树上重跑 py/gates.py
28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书", "执法登记"]}}
```

两红均非本批引入：
- **证书**：mathlib 未装配（`env_missing`），基线同类（r2／r3 报告同项）。
- **执法登记**：台账最新行 commit 与本工作树 HEAD 不一致（本树基 `8abbcc3`，台账最新行 `0b028c1`），属基线账/树错位；改的是签名表，不涉及登记册行。

---

## 四、核签（内容类 E1 代签）

- 证据包：`generated/model/signoff-evidence-packets/h3-signfix.json`｜包哈希 **`ph:9462ba1b977959bf`**｜证据摘要 `ed:6266ce7f20103d16`。
- 七件全过、`missing` 空：见证双向（23 条受影响公式正反例齐、现算 728/728 绿）／推导反例（波及 36 边、红 0）／语义档（降级 39，绿）／身份波（无身份变更、无 rebase 需求）／语义差（17 符号逐条）／期望假（33 条）／潮汐闭合（本批无删除，不要求）。
- 命令（原样）：
  ```
  env PYTHONPATH=py python3 py/signoff.py sign ph:9462ba1b977959bf \
    --delegate m:b52f906d5e9018e0 --actor d \
    --reason "H3 签名修正：17 个符号 type 按 H2 乙类逐条改（15 条正单＋sections/evidence_req 顺手收紧），消 12 条公式（净 -11，AGT-06 因缺 H1 暂多 1），降级 39→39 不升"
  ```
- 落账 `delegated_signed`（tier E1，disposition=evidence，用次 **13/500**，prev `ph:a8c111ec960dac98`）。

---

## 五、为什么降级没降（关键前提，务必并入编排判断）

本批 17 条全属 H2 乙类「签名写窄」。乙类里**没有任何一条**能让一本 fallback 册的公式清零：

- `nameplate-registry`（改后 7 条）：4 条卡 `spec`（G1 泛型）、1 条 `needs_human`（G1）、1 条 `gate`（G1）、1 条 `path_stopped`（H1）。
- `agent-runtime`（19 条）：6 条未定类型符号（`invoked`／`declared_effect`／`impls`／`stalled`／`judged`，G1）＋ H1 收编项＋`time/state` 对不上项。
- `context`（11 条）：`budget`／`ctx`／`intent`／`changed`／`unit_budget`／`entries`／`hits` 等残点，多数靠 H1，个别靠另一族裁口径。
- `tide-transaction`（6 条）：`reverse`（H1）／`closure`／`TID-07`／`count`／`slice`／`⊆`——均不在本批符号表内。

**旁证（不改本支、仅在临时副本叠 H1 未提交代码实测）**：同一份 17 条签名改动＋H1 子类型代码，`--all --semantic` 读数为 **降级 36**、4 本仍 fallback（agent-runtime 15／context 13／nameplate 1／tide 7）。即：**降级 39→36 的下降由 H1 贡献，且仍需 G1 才能翻册**。本支按令没有把 H1 的代码／sorts 面搬进来。

结论：本批验收里「总降级必须下降」这一条**在本支不成立**；建议编排按「H1 先合 → 再校 H3」的顺序复核（届时降级 ≤36），或把「降级下降」判据移到 H1 批。其余判据（错误数不升、公式净消、四门绿、不 merge）全部成立。

---

## 六、边界与未做

- 未改模型书任何条文、未改 `terms.toml`、未动 `object_state`（待泛型，H2 已登记）。
- 未改 `ctx`／`ctx_version`／`budget`／`spec`／`gate` 等 H1／G1 线符号；未做跨册「轮次 `t` 的种类」统一裁定（H2 §六-2 留给裁定）。
- 未 merge（按令只核验不合并）。
- 逐条过程读数（改一条跑一次探针）已在上表逐行记录；探针只调库函数、不落盘。

---

## 七、收口闸 close（`--base master`，只核验不合并）

```
收口闸 close：…/sihankor-wt-h3-signfix（分支 当前／基线 master）
基线红名单来源：台账最近一行（commit=d57bb96b）（2 道红）
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件
  ✓ 泄漏筛（report-only）——无考题面可对，无对象
  ✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名（test_*.py）
  ✗ gates 两趟对照——第二趟比基线多红：证书（不在差分带适用范围）
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check 绿）
  ✓ commit 信息含批号/规范前缀——前缀「feat」＋主题行合固定模板
  ✓ 预测面对账（report-only）——本单无预测面
── 合计：3/7 项红（close 只核验，不合并）
```

三红的性质：
- **无考题件／无题可跑**：本批只改签名表，未新增 `runtime/tests/test_*.py`（工单未要求新题）；这是「纯数据修正批」的结构性形态，不属判据红。
- **gates 两趟对照**：两趟红名单都是 `证书＋执法登记`、`delta=0`；被标红的原因是 `证书`（mathlib 环境缺件）不在差分带适用范围，而基线取的是台账旧行 `d57bb96b`（本树基 `8abbcc3`、master 已前移到 `12d6649`），基线本身过期。非本批引入。
