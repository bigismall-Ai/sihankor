# H5 乙批签名修正报告（9 条；worktree `h5-signfix2`）

> 工作树 `sihankor-wt-h5-signfix2`｜分支 `law/sign-fix2`｜租约 `ls-721b1ff800926e53`｜基底 `master@d2caf87`
> 范围：只改 `core/law/signature.toml` 的 9 个 `type`；模型书、`sorts.toml`、`py/` 零改动。

---

## 〇、结论先行（给不看前情的人）

1. **为什么开始**：H1（id→content 子类型）与 H3（17 条签名写窄）都已合入 master；H5 要在合并后的基线上把「乙批」9 个符号的签名一次收干净，压掉未定类型公式与降级数。
2. **干了什么**：照单逐条改 9 个 `type`，**一条一改、改完即跑 Lean 语义档探针**；任何一条读数上升即回滚（本次零回滚）。
3. **结果**：**未定类型公式 33 → 23**（逐本 agent-runtime 6／context 8／nameplate 6／tide 3，与预期逐本一致）；**降级 36 → 34**。符号门 arity 0、推导 195 边红 0、见证 728/728 全绿；`gates.py` 26/28（两红为基线既有）。
4. **签核没签成（如实报）**：本工作树基线上 `AGT-17` 有一条**既有 Lean 红**（干净 master 副本复现，非本批引入），证据包第③件「Lean 语义档绿」不过，代签被 **refused**（缺一不签）。按纪律**没有伪造绿、没有为过签改范围外符号**。建议父会话先修 `AGT-17` 再重签（见 §五）。
5. **第 8 条 `closed.value` 没回滚**：它不是布尔开关——公式 `TID-07 closed.value = fold(L, closure_check)` 里 `fold` 返回 `set id`，改 `set id` 后该条真定型（tide 未定量 5→4），故保留；布尔开关是另一个符号 `closed.test(x)`。

---

## 一、逐条改动与逐条读数（一条一改，改完即跑）

| # | 符号 | 旧 → 新 | 本条后：未定量（总） | 本条后：降级 | 判定 |
|---:|---|---|---:|---:|---|
| — | （改前基线） | — | **33**（14+8+6+5） | **36** | 基线 `AGT-17` 已红 |
| 1 | `invoked` | `（空）` → `id -> id` | 30 | 36 | 消 3 条（agent 14→11） |
| 2 | `rec_pair` | `content -> prod id content` → `content -> prod id id` | 29 | 36 | 消 1 条（agent 11→10） |
| 3 | `impls` | `（空）` → `id -> set id` | 28 | 36 | 消 1 条（agent 10→9） |
| 4 | `result_in_turn` | `time -> content` → `id -> id` | 27 | 36 | 消 1 条（agent 9→8） |
| 5 | `call_state` | `id -> id` → `id -> state` | 27 | 36 | 未变，未升，保留 |
| 6 | `transition` | `id -> id -> id` → `id -> state -> state` | 26 | 36 | 消 1 条（agent 8→7） |
| 7 | `judged` | `（空）` → `id -> count` | 25 | **34** | 消 1 条（agent 7→6），降级 -2 |
| 8 | `closed.value` | `bool` → `set id` | 24 | 34 | 消 1 条（tide 5→4），保留（见 §三） |
| 9 | `catalog` | `id -> set claim` → `id -> set content` | **23** | **34** | 消 1 条（tide 4→3） |

**零回滚**。第 5 条读数不变但未上升，按「不上升即留」保留。

---

## 二、验收读数（原样）

### 2-1 Lean 语义档（`py/lean_sketch.py --all --semantic`）

```
  [FAIL] agent-runtime｜公式 43｜降级 13｜语义 fallback｜406 行｜0.23s｜exit 1
  [PASS] anchor-algebra｜公式 9｜降级 0｜语义 typed｜98 行｜exit 0
  [PASS] blobstore｜公式 5｜降级 0｜语义 typed｜63 行｜exit 0
  [PASS] context｜公式 29｜降级 13｜语义 fallback｜289 行｜exit 0
  [PASS] evidence｜公式 5｜降级 0｜语义 typed｜64 行｜exit 0
  [PASS] evolution-control｜公式 8｜降级 0｜语义 typed｜94 行｜exit 0
  [PASS] intent｜公式 27｜降级 0｜语义 typed｜198 行｜exit 0
  [PASS] layer-boundary｜公式 25｜降级 0｜语义 typed｜179 行｜exit 0
  [PASS] lease｜公式 14｜降级 0｜语义 typed｜138 行｜exit 0
  [PASS] memory｜公式 15｜降级 0｜语义 typed｜140 行｜exit 0
  [PASS] nameplate-registry｜公式 18｜降级 1｜语义 fallback｜146 行｜exit 0
  [PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed｜100 行｜exit 0
  [PASS] session-convergence｜公式 7｜降级 0｜语义 typed｜77 行｜exit 0
  [PASS] tide-transaction｜公式 38｜降级 7｜语义 fallback｜288 行｜exit 0
  共 14 本：绿 13、红 1｜总耗时 2.76s
```

末行 JSON 关键读数：`"status": "reject"`、`"degraded": 34`、`"red": [{"book":"agent-runtime","fact_id":"AGT-17",…}]`。

逐本「整册 fallback 定不了类型」条数（机器从各册头注现读）：

| 书 | 改前 | 改后 |
|---|---:|---:|
| agent-runtime | 14 | **6** |
| context | 8 | **8**（本批不涉） |
| nameplate-registry | 6 | **6**（本批不涉） |
| tide-transaction | 5 | **3** |
| **合计** | **33** | **23** |

### 2-2 符号门

```
{"tool": "symbols", "status": "ok", … "arity_conflict": 0 …}
```

### 2-3 推导门

```
{"tool": "derive-check", "status": "ok", "detail": {"edges": 195, "red": 0, "yellow_decided": 195, "yellow_undetermined": 0}}
```

### 2-4 见证门

```
夹具 699 条，728/728 项通过｜公式源：mathematical-model／witness
{"tool": "witness", "status": "ok", "detail": {"cases": 699, "failed": []}}
```

### 2-5 总门禁（`py/gates.py` 只跑一次）

```
  [FAIL] 证书  ← ✅ 人签条目证据齐备（0 条欠账、0 条被证伪）
  [PASS] …（其余 25 项）
  [FAIL] 执法登记  ← 门禁台账过旧：最新行 commit 50664cfa… ≠ HEAD d2caf873…——在 HEAD 干净树上重跑 py/gates.py
  28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书", "执法登记"]}}
```

两红均基线既有（证书＝mathlib 环境缺件；执法登记＝工作树未提交、台账 commit 对不上 HEAD），与 H3 报告同形。

---

## 三、第 8 条 `closed.value` 的判定（尾巴项）

- 原值 `bool`，本单要求 `set id`；要求是「若改完发现它其实是布尔开关（不是一组 id），回滚并标『转戊·待裁』」。
- 实证：`core/mathematical-model/tide-transaction.toml:130` 为 `closed.value = fold(L, closure_check)`；`fold` 在册签名 `set content -> content -> set id`，故右侧类型为 `set id`。改成 `set id` 后 `TID-07` 由「定不了类型」转为可定型（tide 未定量 5→4），且总降级/未定量均下降、无新增红。
- 结论：**`closed.value` 是被折叠出来的 id 集合，不是布尔开关**（布尔开关是 `closed.test(x)`，它是另一符号）。**保留 `set id`，不标『转戊·待裁』**。

---

## 四、签核（如实报：被基线既有红挡住）

- 证据包已按内容类 E1 现算：包哈希 **`ph:ce23ab0c78c46bca`**｜证据摘要 `ed:0deafad4641f613b`；六件里 **5 件 ok**，**缺第③件 `lean_semantic`**。
- 代签命令（原样）：
  ```
  env PYTHONPATH=py python3 py/signoff.py sign ph:ce23ab0c78c46bca \
    --delegate m:b52f906d5e9018e0 --actor d \
    --reason "H5 乙批签名修正 9 条（invoked/rec_pair/impls/result_in_turn/call_state/transition/judged/closed.value/catalog）"
  ```
- 实际返回（原样）：
  ```json
  {"tool": "signoff", "status": "refused", "detail": {"packet_hash": "ph:ce23ab0c78c46bca",
   "delegate": "m:b52f906d5e9018e0",
   "reason": "证据包缺件（缺一不签，绝不降级为普通签）：③ lean_sketch --semantic 绿且降级数不增",
   "missing": ["lean_semantic"], "ledger": "core/law/signoffs.ndjson"}}
  ```
- **零落账**；为免缺件包污染 `核签` 门，未签的证据包文件已删除。

### 4-1 为什么不是本批的红

在**干净 master 副本**（`git worktree add --detach … master`，未叠本批任何改动）上原样跑同一命令，读数：

```
  共 14 本：绿 13、红 1
  "degraded": 36, "red": [{"book": "agent-runtime", "fact_id": "AGT-17", "where": "agent-runtime.lean:270"}]
```

即 `AGT-17` 红是 `d2caf87`（H1 合并）自带，本批 9 条前后该红**未增未减**（基线红 → 基线红）。

### 4-2 红的内容与疑似成因（供父会话定位，本批不动 `py/`）

- 报错：`agent-runtime.lean:269/270:99: Application type mismatch: The argument Coerced.wo.snap (Coerced.intent.envelope h) has type SContent but is expected to have type …`
- 公式：`AGT-17 start(s) → … wo(s) = wo.snap(intent.envelope(h)) …`；`wo : id -> id`、`wo.snap : set claim -> content`，等号左 id、右 content。
- 疑似成因：`Eq` 的第一实参 `wo(s)` 先把类型定成 `SId`，第二实参再要求 `SId`——coercion（`id → content`）只在「期待类型已是 content」时才触发，等号位以元变量推断时**不触发**。这是 `py/lean_sketch.py` 合一/翻译面的既有缺陷，不在本单授权范围（`py/` 禁碰）。

---

## 五、边界与建议下一步

- 未改模型书、`sorts.toml`、`py/`、词册；`generated/lean/` 为跑闸副产物，已还原（按 H3 先例不入本批提交）。
- 未 merge；未新增考题件。
- 建议：① 先修 `AGT-17`（等号位 coercion 不触发，属 H1 子类型引擎面）→ `lean_semantic` 转绿；② 再按同一包哈希或重建包做 E1 代签；③ 本批 9 条签名可先单独入库（不依赖签核闸）。
