# R3 tide/nameplate/context 残余类型施工报告

工作树：`sihankor-wt-r3-tide`／分支：`law/types-tide`／基底：`master`（82daabc）
租约：`ls-2ac1db4b7dd5c601`

## 〇、结论先行（给不看细节的人）

1. **填 5 条、拆 0 条、记缺口 3 条**：本轨五个符号全部补上 `type`——
   `ebb.all`＝`set content`、`flow.all`＝`set content`、`edge.all`＝`id -> set id`、
   `auto`＝`content`、`match`＝`set claim -> content`。
2. **tide／nameplate／context 三本都没有转成真类型（fallback 照旧）**：不是本轨五个符号没填，
   而是三本各自被**已登记或本批新登记的表达力缺口**挡住（context←`declared` 等、
   nameplate←`gate`＋`spec`、tide←`count`）。缺口不拆名、不谎报，按纪律登记。
3. **验收全绿**：`derive_check` 195 边／红 0／判不了 0；`witness` 699 例 728/728；
   `symbols` 绿、`arity_conflict` 0；`lean_sketch --all --semantic` 14 本绿、
   **降级 39→39（不升）**、已定类型符号 560→565。
4. **`auto` 的「真两义」经核实不成立**：NPL-12 的 `claim` 读法来自 `gate` 的既有缺口，
   不是 `auto` 本身两义；拆 `auto` 也救不了 NPL-12（`parseable` 仍要 `content`）。
   证据与反证见 §三，故本轨**没有为拆而拆**。

---

## 一、逐符号表（出现式 → 病型 → 处置）

| 符号 | 册 | 出现式 | 判病型 | 处置 |
|---|---|---|---|---|
| `ebb.all` | tide | THM-01 `count(ebb.all)`；模型赋值 `["er1"]` | 可填＋跨符号参数冲突 | 定 `set content`（账本 `L : set content`、`ebb.record : … → content`）。`count : set claim → count` 的冲突归 `count` 的泛型缺口，不改本名。 |
| `flow.all` | tide | THM-01 `count(flow.all)`；模型赋值 `["fr1"]` | 可填＋跨符号参数冲突 | 定 `set content`（同上，`flow.record : … → content`）。 |
| `edge.all` | tide | TID-11 `e ∈ edge.all(x)`（x 是点）、THM-01 `count(edge.all(G))`（G 是图） | 跨符号参数冲突（受事 `id` vs `set id`）＋`count` 冲突 | 定 `id -> set id`：与 `anchor.edge.all : id -> set id` 及 TID-11 同口径。THM-01 的图读法另记 expr-gap（`edge.all` 条）。 |
| `auto` | nameplate | NPL-05／NPL-13 `auto(spec(i))`；NPL-12 `auto(s) ⟺ parseable(s) ∧ gate(s) ≠ none` | 可填（不是真两义，见 §三） | 定 `content`（受事是规格文）。NPL-12 的 `claim` 来自 `gate` 缺口；NPL-05／13 的 `id` vs `claim` 来自 `spec` 缺口——两条都不由 `auto` 承担。 |
| `match` | context | CTX-05 `query(q,t) ∧ resolvable(q) ∧ match(q,s)`；`selected(s,t)` | 可填 | 定 `set claim -> content`：`q` 被 `query`／`resolvable` 钉成 `set claim`，`s` 被 `selected` 钉成 `content`。CTX-05 由 3 条错降为 0 条错。 |

- 状态：`ebb.all`／`edge.all` 原有 `term`（`receipt`／`wiring`），随类型同步提 `stable`；
  `flow.all`／`auto`／`match` 无词条，保持 `proposed`（不伪称已裁）。
- 未改任何公式文本、未改任何名字与元数，故**指纹零漂移、无需 rebase**；
  三本整册模型（`py/witness/book-model/{tide-transaction,nameplate-registry,context}.toml`）
  **无需同步**（本批没有改其所解释的式子），14 本整册模型仍全真。

---

## 二、表达力缺口（`core/law/expr-gap.toml`，本批 +3）

| 符号 | 各读法（fact_id） | 缺什么 | 影响 | 处置 |
|---|---|---|---|---|
| `count` | `set content`：THM-01（ebb.all／flow.all）；`set id`：THM-01（edge.all(G)）；`set claim`：AGT-27、INT-01、LSE-06/13/14、MEM-02/08/14 | 集合的元素种类参数化（`∀ α. set α → count`） | 5 本书、9 条公式 | `not_split`：四本已真类型的书仍按 `set claim` 用，拆名会把「数个数」一个意思劈开。 |
| `spec` | `claim -> content`：ONT-16；`id -> content`：NPL-01/02/04/05/13 | 受事种类参数化（组件 vs 铭牌） | 2 本书、6 条公式 | `not_split`：改 `spec` 为 `id` 会把层界册的组件链（param／comp／accepts）整体拖下水；拆名割裂「规格文」。 |
| `edge.all` | `id`：TID-11；`set id`：THM-01 | 「取全部边」的受事参数化（点 vs 图） | 1 本书、2 条公式 | `not_split`：P5-E 已把计划步分出（`step.all`），再拆会与既有裁定面打架；且 THM-01 已被 `count` 挡住，拆也翻不动。 |

`symbols.py` 现报缺口 5 条（原 `declared`／`gate` ＋ 本批 `count`／`spec`／`edge.all`），
只作固定黄行，不新增门。

---

## 三、`auto` 的「真两义」核实（为什么不拆）

任务书的病根写「NPL-12 要 claim、NPL-05 要 content」。逐式复算后，两处读法的真正来源是：

1. **NPL-05／NPL-13**：`auto(spec(i))`。`spec : claim -> content`，所以 `auto` 的实参是
   `content`；同式里 `needs_human(i)` 要 `id`，冲突落在 `spec` 的**入参**（claim vs id），
   不在 `auto`。
2. **NPL-12**：`auto(s) ⟺ parseable(s) ∧ gate(s) ≠ none`。`parseable : content`、
   `gate : claim -> claim`，`s` 同时被逼成 `content` 与 `claim`；这是 `gate` 的既有
   表达力缺口（expr-gap 原第 2 条已把 NPL-12 列为「规格」读法）。
   把 `auto` 拆成 `auto`＋`auto.claim` 后，NPL-12 的 `s` 仍被 `parseable(s)` 钉成
   `content`，照样红——**拆名不解决任何一条**，只会把「规格能不能自动判」一个意思劈成两半。

故按 expr-gap 的既定口径（「同一关系被套在不同类型实参上＝泛型缺口，非命名问题」）登记
`spec` 与既有 `gate`，`auto` 按单一语义填 `content`。

---

## 四、验收（真实读数）

### 4.1 `py/derive_check.py`

```
{"tool": "derive-check", "status": "ok",
 "detail": {"edges": 195, "mode": "strict", "red": 0,
            "yellow_decided": 195, "yellow_undetermined": 0,
            "counterexamples": [], "books": 14, "books_yellow": []}}
```

### 4.2 `py/witness.py`

```
夹具 699 条，728/728 项通过｜公式源：mathematical-model／witness
{"tool": "witness", "status": "ok", "detail": {"cases": 699, "failed": [], "selftest": false}}
```

### 4.3 `py/symbols.py`

```
{"tool": "symbols", "status": "ok",
 "detail": {"formulas": 255, "symbols": 541, "rows": 583, "variables": 134,
            "missing_in_table": [], "arity_conflict": 0, "double_read": 0,
            "expr_gap": {"entries": 5,
                         "symbols": ["declared", "gate", "count", "spec", "edge.all"],
                         "problems": []},
            "problems": []}}
```

### 4.4 `py/lean_sketch.py --all --semantic`

```
语义档：开｜种类 18｜已定类型符号 565｜未定类型符号 18
[PASS] agent-runtime｜公式 43｜降级 16｜语义 fallback
[PASS] context｜公式 29｜降级 15｜语义 fallback
[PASS] nameplate-registry｜公式 18｜降级 1｜语义 fallback
[PASS] tide-transaction｜公式 38｜降级 7｜语义 fallback
其余十本：降级 0｜语义 typed
共 14 本：绿 14、红 0
degraded = 39（改前 39，不升）
```

三本为什么不转真类型（逐本点名，均为缺口不拆）：

- **context**：`declared`（已记缺口，CTX-13/14/15/22）＋`ref`（R2 轨）＋一批 `id`/`content`
  与 `time`/`count` 旧口径（`ctx`／`budget`／`ctx_version` 与 agent-runtime 共用，留给 R2 对齐）。
- **nameplate**：`gate`（已记缺口，NPL-06/12）＋`spec`（本批记缺口，NPL-01/02/04/05/13）＋
  `catalog_immutable`／`path_stopped` 两处册内旧口径（非本轨符号，未动）。
- **tide**：`count`（本批记缺口，THM-01）＋`reverse`／`closure`／`fold`／`slice`／`catalog`
  等册内旧口径（非本轨符号，未动）；本轨已把 TID-11 的 `edge.all` 从「无类型」清成可判。

---

## 五、`gates.py` 一次（收工跑）

在 HEAD `e2f2999` 干净树上跑：

```
28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书", "执法登记"]}}
```

基线对照：把未改动的基底 `82daabc` 单独 check-out 到 `/tmp/sihankor-r3-base` 跑同一命令：

```
28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书", "执法登记"]}}
```

**本批零新增红**：两红与基底同类——「证书」是本机 mathlib 环境缺件（输出行本身仍 ✅）；
「执法登记」是 S2 之后的已知自锁（跑门会把生成面按旧骨架重渲成 dirty，基底同红）。
本批已把重渲后的执法候选面随 `chore(r3)` 一笔收进提交，干净树上不再多加红。

---

## 六、核签（内容类 E1 代签）

- 证据包：`generated/model/signoff-evidence-packets/r3-tide.json`，包哈希 **`ph:a8c111ec960dac98`**。
- 七件全过、`missing` 空：见证双向（6 条受影响公式正反例齐、现算全绿）／推导反例（波及 12 边、红 0）／
  语义档（降级 39）／身份波（无身份变更）／语义差（5 符号逐条）／期望假（6 条）／潮汐闭合（本批无删除，不要求）。
- 命令（原样）：
  ```
  env PYTHONPATH=py python3 py/signoff.py sign ph:a8c111ec960dac98 \
    --delegate m:b52f906d5e9018e0 --actor d \
    --reason "R3 tide/nameplate/context 残余类型：5 条补 type（ebb.all／flow.all／edge.all／auto／match），拆 0 条，记 count／spec／edge.all 三条表达力缺口；降级 39→39 不升"
  ```
- 落账 `delegated_signed`（tier E1，disposition=evidence，用次 **11/500**，prev `ph:540b39c5…`）。

---

## 七、与 R2（agent-runtime 轨）的对齐（已对过其报告 `REPORT-r2-agentrt.md`）

1. **`count` 两边一致**：本批记 `count` 泛型缺口、类型保持 `set claim → count`；
   R2 也把 `impls` 记缺口并明写「被 `count: set claim` 与 `verifiers: set id` 两向钉死」，
   没有改 `count`——两轨不会互拆台。
2. **`ctx`／`ctx_version`／`budget` 两边都没动**：R2 报告 §〇-4 明写 agent-runtime 未转真类型
   的原因是「`charter`／`ctx_version`／`child`／`tree`／`wo`／`output` 等 15 处 content↔id 相抵」，
   并注「不属本轨授权」。本批同样按令没在这三处先斩；这三处留给后续对齐批。
3. **`ref` 已由 R2 拆名**（`ref`／`ctx_ref`），都返回 `ref` 种类，而 `resolvable` 仍是
   `set claim`，所以 context 的 CTX-16 仍不会被这次拆名救活——本批按令没碰 `ref`／`resolvable`。
4. **合并注意**：两轨都往 `core/law/expr-gap.toml` 末尾追加条目、都重渲了 `generated/lean/`
   与 `AGENTS.md`——合并时这三处会有文本冲突，按「两边条目都留、生成面合并后重渲」处理，
   不要手挑一边。

---

## 八、交付清单

```
91687a1 feat(r3): 补 tide/nameplate/context 残余类型 5 条＋记 3 条表达力缺口
e2f2999 chore(r3): E1 代签入账（包 ph:a8c111ec960dac98）＋AGENTS 重渲＋执法候选面重渲
（本笔）docs: R3 tide 施工报告（逐符号表＋缺口＋收口读数）
```

未 merge；close 用 `--base master`。

## 九、收口 close（`--base master`，只核验不合并）

首跑 4/5 红，唯一非结构性红是「末笔提交主题行」带了 `(r3)`（模板要求 `前缀: 描述`）。
修末笔（本报告一笔改 `docs:`）后复跑读数：

```
收口闸 close：sihankor-wt-r3-tide（分支 law/types-tide／基线 master）
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件
  ✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名（test_*.py）
  ✗ gates 两趟对照（第二趟不劣于基线红名单）——第二趟比基线多红：证书
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「docs」＋批号描述在位＋主题行合固定模板
── 合计：3/5 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "reject",
 "detail": {"failed": 3, "baseline": ["聊天口", "执法登记"],
            "baseline_source": "台账最近一行（commit=d57bb96b）"}}
```

三条结构红/环境红的性质：

1. **考题两红是结构性的**：本批是纯法源＋类型字典批，按令不碰 `runtime/` 与
   `experiments/rigs/**/test_*.py`，分支自然没有考题件——close 对所有「只改法源」批的固定红。
2. **gates 对照红「证书」**：基线台账行 `d57bb96b` 是旧环境（红「聊天口／执法登记」），本机实跑
   红「证书／执法登记」；两趟自身一致（first＝second），多出的「证书」是 mathlib 环境缺件，
   与基底 `82daabc` 实跑同项（§五已给基线对照）。
