# R2 agent-runtime 残余类型施工报告（worktree：sihankor-wt-r2-agentrt／分支：law/types-agentrt／基底：master）

## 〇、结论先行

1. **拆了 2 条**（真两义）：`ref` → `ref`／`ctx_ref`，`nudged` → `nudged`／`nudged_window`。
2. **记缺口 7 条**（跨符号参数冲突／表达力缺口）：`declared_effect`、`declared_risk`、`plate_at`、`invoked`、`impls`、`judged`、`stalled`。
3. **可填并提 stable 的：0 条**——这 9 个符号没有一个是「自己一处干净」的；不是不会填，是每个受事位都被另一个符号的窄签名钉住了（逐条见表）。
4. **agent-runtime 未转真类型**（仍 fallback、降级 16）。原因不在本批 9 个符号，而在**另一批**残余冲突：`charter`／`ctx_version`／`child`／`tree`／`wo`／`output`／`must_review`／`result_in_turn`／`transition` 等 15 处 content↔id 相抵（不属本轨授权，见 §三）。
5. 四道验收门全绿：`derive_check` 195 边红 0／判不了 0；`witness` 728/728；`lean_sketch --all --semantic` 14 本绿、**降级 39 不升**；`symbols` 绿、`arity_conflict 0`、缺口台账 9 条无红。
6. 总门禁 `py/gates.py` 跑一次：22/28 绿；6 红全部有据（见 §五），无本批新增判据红。

---

## 一、逐符号对表（病型／处置／依据）

| # | 符号 | 出现式（fact_id） | 病型 | 处置 | 依据 |
|---|---|---|---|---|---|
| 1 | `declared_effect` | AGT-15：`declared(declared_effect(e))`／`(declared_effect(e), declared_risk(e)) = plate_at(…)`／`canon_tuple((subj(e), declared_effect(e), …))` | 跨符号参数冲突 | 记 `expr-gap`（不拆、不填） | 同一实参（字段值）被 `declared: set content` 与 `canon_tuple: …content…` 两向钉死；根在 `declared`（已冻结台账），本轨改不动 |
| 2 | `declared_risk` | AGT-15：同 `declared_effect` 的对称两处 | 跨符号参数冲突 | 记 `expr-gap` | 同上；与 1 同源 |
| 3 | `plate_at` | AGT-15：`(declared_effect(e), declared_risk(e)) = plate_at(epoch(sess(e)), subj(e))` | 跨符号参数冲突 | 记 `expr-gap` | 参数位（epoch 结果、subj）本可定 content；但返回的二元组元素种类随 1／2 的歧义走，写不出 |
| 4 | `invoked` | AGT-02／03／10／15／21／31 | 跨符号参数冲突 | 记 `expr-gap` | 设备位 d 被 `registered`／`rec_pair`（content）与 `effect`／`pending_sign`（id）两向钉死；id↔content 无升降档 |
| 5 | `impls` | AGT-27：`count(impls(w))`；AGT-28：`v ∈ impls(w)` | 跨符号参数冲突 | 记 `expr-gap` | 实现者集被 `count: set claim → count` 与 `verifiers: id → set id` 两向钉死；需要参数化集合元素种类 |
| 6 | `judged` | AGT-40：`judged(b) / total(b) ≥ min_ratio(b)` | 跨符号参数冲突 | 记 `expr-gap` | 受事 b 被 `score`／`ledger_ok`（id）与 `total`（content）两向钉死 |
| 7 | `stalled` | AGT-36：`stalled(m, t, k) ⟺ (k − last_progress(m,t) > stall_threshold(m) ∧ ¬advanced(m,t))` | 跨符号参数冲突 | 记 `expr-gap` | m／t 被 `advanced`（content→time）与 `last_progress`（id→id→time）钉死；k 被 `time` 与 `stall_threshold`（count）钉死；time↔count 无升降档 |
| 8 | `ref` | context CTX-16：`resolvable(ref(s))`；agent-runtime AGT-13：`resolvable(ref(ctx(a,t)))` | **真两义** | **拆名**：`ref`（content→ref，小节读法）／`ctx_ref`（set content→ref，整份上下文读法） | 两读的受事不同（单个小节 vs 整份上下文），一个参数种类写不下；照 P5-B `tokens`／`ctx_tokens` 的整份 vs 小节拆名先例。AGT-13 改用 `ctx_ref`，context 册一字未动 |
| 9 | `nudged` | AGT-24：`nudged(t)`（t 为静默窗口）；AGT-37：`nudged(w)`（w 为工作片） | **真两义** | **拆名**：`nudged`（id，工作片读法，AGT-37 保留）／`nudged_window`（time，静默窗口读法，AGT-24 改用） | 两读的受事是不同物件（时刻窗口 vs 工作片），非同一受事的参数冲突；整册模型里本就是 `nudged(t1)`、`nudged(w0)` 两条独立赋值，拆名即如实分型 |

**判据口径**（与任务书一致）：同一受事位被两个符号钉成两种种类→跨符号参数冲突，禁止拆名、改不动即记缺口；同一名字套在**两种不同物件**上→真两义，拆名。

---

## 二、改了哪些东西

### 1) 模型书（只动 agent-runtime 一条本册，未碰 context／tide／nameplate）

- `core/mathematical-model/agent-runtime.toml`
  - AGT-13：`resolvable(ref(ctx(a, t)))` → `resolvable(ctx_ref(ctx(a, t)))`
  - AGT-24：`nudged(t)` → `nudged_window(t)`

### 2) 符号表 `core/law/signature.toml`

- `ref`：填 type `content -> ref`，note 改「小节读法，拆名留本行」。
- 新增 `ctx_ref`：function，arity 1，type `set content -> ref`。
- `nudged`：填 type `id`，note 改「工作片读法」。
- 新增 `nudged_window`：predicate，arity 1，type `time`。
- 四条均 `status=proposed`（词册无对应词条，不伪造 term、不提 stable；stable 硬要求 type＋term 齐）。
- 其余被拆／记缺口的符号行**一字未改**（`declared`／`gate` 两行未动）。

### 3) 表达力缺口台账 `core/law/expr-gap.toml`

- 追加 7 条（`declared_effect`／`declared_risk`／`plate_at`／`invoked`／`impls`／`judged`／`stalled`），每条六格＋readings（fact_ids＋requires）；`decision=not_split`。
- `declared`／`gate` 两条原样保留，未改。

### 4) 整册模型与见证夹具（随拆名同步）

- `py/witness/AGT-13.toml`：3 处 `ref` → `ctx_ref`。
- `py/witness/AGT-24.toml`：3 处 `nudged` → `nudged_window`。
- `py/witness/book-model/agent-runtime.toml`：`ref([[cx1]])` → `ctx_ref([[cx1]])`；`nudged(t1)` → `nudged_window(t1)`（`nudged(w0)` 保留）。
- 语义未动：改名前后见证判值逐条相同（728/728）。

### 5) 指纹变更申报 `core/law/rebases/r2-agentrt-split.toml`

- AGT-13 `si:bf165b4c01302b28 → si:cfa94dcf833b3a4f`（ref→ctx_ref）
- AGT-24 `si:46175b7043e45b36 → si:ed283539a9424a8c`（nudged→nudged_window）
- AGT-37 `si:30761bce0cdcdd80 → si:0ae8be0ac48fafb4`（上游 AGT-24 变，派生身份随动）
- `py/tide_poc.py` 复跑：指纹漂移均有申报、无残留、身份表对回账本，全 PASS。

### 6) 生成面（一律工具重渲，未手写）

`generated/model/`（identities／model-index／symbols／kernel-vectors／rust-identities）、`generated/lean/agent-runtime.lean`、`generated/view/index.html`、`generated/selftest/`、`AGENTS.md`（guide 重渲）。
`runtime/tests/test_math_governance_b88.py` 的前缀 sha256 钉值随 agent-runtime.toml 改动更新（改夹具不改判据，照 P5-B 先例）。

---

## 三、为什么 agent-runtime 没转真类型（诚实报账）

把这 9 个符号按最自然的读法全部喂进类型推理后，本册仍有 **15 条**公式因**别的符号**冲突而判不了，例如：

| 公式 | 残留冲突（非本轨符号） |
|---|---|
| AGT-01 | `charter: id→content` 与 `registered` 的实参种类相抵 |
| AGT-04 | `ctx_version: id→id→content` 与 `registered` 相抵 |
| AGT-08 | `child` 实参 content↔id |
| AGT-11 | `tree` content↔id |
| AGT-14／AGT-17-19／AGT-20 | `ctx`／`wo`／`output` 的 content↔id |
| AGT-30／AGT-31 | `must_review`／`pending_sign` content↔id |
| AGT-35／AGT-38 | `result_in_turn` id↔time、`transition` state↔id |

这些是另一批符号的欠账（本轨授权只到名下 8＋1 个符号），故本册维持 fallback、降级 16 不变；全册降级仍 39（**只降不升**）。

---

## 四、四道验收门读数（每条处置完即跑，收尾复跑）

| 门 | 命令 | 读数 | 判 |
|---|---|---|---|
| 推导边 | `python3 py/derive_check.py` | 边 195｜红 0｜已判定 195｜判不了 0 | 绿 |
| 见证 | `python3 py/witness.py` | 夹具 699｜**728/728** 通过 | 绿 |
| 语义档 | `python3 py/lean_sketch.py --all --semantic` | 14 本绿、红 0｜**降级 39**（基线 39，未升）｜typed_symbols 560→564 | 绿 |
| 符号 | `python3 py/symbols.py` | 公式 255｜符号 543｜表行 585｜**arity_conflict 0**｜缺口台账 9 条无红 | 绿 |

---

## 五、总门禁（`py/gates.py` 只跑一次，原样贴）

```
28 道门：22/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed":
 ["自检", "证书", "内核对表", "提交门", "执法登记", "真机运行时"]}}
```

| 红门 | 性质 | 处置 |
|---|---|---|
| 自检 | 57/58；唯一红＝「正脸与已提交版一致」——跑门时改动未提交 | 提交后自然转绿 |
| 证书 | mathlib 未装配（`env_missing`），非证明失败 | 环境缺件（基线同类） |
| 内核对表 | rust-identities 不新鲜 | 已 `python3 py/kernel_check.py` 重产，复跑绿 |
| 提交门 | 钩子实跑红（工作区未提交） | 提交后由钩子链复跑 |
| 执法登记 | 门禁台账过旧＋候选面随符号表变 | 已 `enforcement_registry.py scan` 重产；台账待提交后重跑 |
| 真机运行时 | b88 考题钉 agent-runtime 前缀 sha | 已按新前缀更新钉值，单跑复绿 |

> 说明：`自检／提交门／执法登记` 的红都属于「跑门时工作区有未提交改动」，按仓规提交后重跑即绿；`证书` 是 mathlib 环境缺件（基线同项）；本批没有引入任何判据红。

### 五·一、收口闸 close（`--base master`，只核验不合并）

```
收口闸 close：…/sihankor-wt-r2-agentrt（分支 law/types-agentrt／基线 master）
  ✓ 分支相对 master 有提交且 diff 含考题文件——3 笔提交；考题件：runtime/tests/test_math_governance_b88.py
  ✓ 考题实跑绿——test_math_governance_b88:绿
  ✗ gates 两趟对照——第二趟比基线多红：证书（不在差分带适用范围；基线 commit=d57bb96b）
  ✓ 补笔检查——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「docs」＋批号描述在位＋主题行合固定模板
── 合计：1/5 项红（close 只核验，不合并）
```

唯一红＝`证书`：两件 `CONV-07／CONV-01` 判 `env_missing`（`lean/analysis/.lake/packages/mathlib` 未装配，**证明失败 0**），非本批引入、非判据红。`执法登记` 在 close 两趟里属基线红（账本行脏于跑门时），delta=0。

---

## 六、边界与未做

- 未动 `declared`／`gate`（台账冻结）；未动 tide／nameplate／context 的其它符号；context 模型书一字未改。
- 未 merge；close 走 `--base master`；代签 `--delegate m:b52f906d5e9018e0 --actor d`。
- 证据包：E1 内容类七件现算全 ok（witness_bidirectional／derive_counterexample／lean_semantic／identity_wave／semantic_diff／expected_false／tide_closure），包 `generated/model/signoff-evidence-packets/E1-r2-agentrt.json`（`ph:a038ab66fce1300e`），已按授权状 `m:b52f906d5e9018e0` 由 `d` 代签落账（`delegated_signed`，tier=E1，used 11/500）。
- 效果归因：本批同批改动含「2 处拆名＋7 条台账＋生成面重渲」，属**多变量同批**，按纪律标 **confounded**；单看「降级数」可由拆名前的 fallback 原账直接对表（39→39），但 typed_symbols +4 归因于新增/回填的 4 条类型清晰可查（`ref`／`ctx_ref`／`nudged`／`nudged_window`）。
