# M1 ledger 谓词补型报告（11 条；worktree `m1-ledger-sig`）

> 工作树 `sihankor-wt-m1-ledger-sig`｜分支 `law/ledger-signatures`｜租约 `ls-18d6fda92066c287`｜基底 `master@1ad7785`
> 范围：只改 `core/law/signature.toml` 的 11 个 `type`（空串 → 具体类型）。公式语句、`count`、`declared`、`py/` **零改动**。

---

## 〇、结论先行（给不看前情的人）

1. **为什么开始**：账册 `ledger` 的 7 条公式里有 **6 条 Lean 语义档定不了类型**，整册退旧译法（fallback）。主编排只读诊断拆成两半：一半卡在 `count` 是单态（`count : set claim → count`，装不下 `count(parents(p))`），另一半卡在 11 个谓词**签名空槽**。本批只做第二半——**只补签名，不碰 `count`**（`count` 泛型归另一条轨道 L2）。
2. **干了什么**：照单把 11 条谓词的 `type` 从空串填上（一条一填、每条跑一次 `lean_sketch --all --semantic`），并做内容类 E1 代签。
3. **结果**：ledger **未定类型 6 → 2**（只剩 `PGL-03`、`PGL-13`，两条都还卡 `count`）；全库降级 **33 → 33（不增）**；**其余 14 本 Lean 生成书逐字节零差异**；四门（推导／见证／符号／核签）全绿。
4. **如实说**：**ledger 仍是 fallback，没有修好**——只差 `count` 的那两条，要等 L2。本批不是「ledger 修好了」，是「谓词那一半清完了」。
5. **下一步**：L2 把 `count` 泛型化（或多态化）后，ledger 这 2 条应一并归零，届时整册才转 `typed`。

---

## 一、11 条补型表（改后值）

| # | 符号 | 旧 `type` | 新 `type` | 公式位／复算依据 |
|---:|---|---|---|---|
| 1 | `genesis` | `""` | `id` | PGL-03 `genesis(p)`，`p ∈ Pg`；`Pg : set id` ⇒ 实参是 id；谓词取单参本名形 |
| 2 | `ancestor` | `""` | `id -> id` | PGL-03 `ancestor(p,p)`、PGL-09/13/14 `ancestor(a,b)`；同册 `parents/batch/mset` 皆 `id -> set id`，元素为 id |
| 3 | `nodup` | `""` | `set id` | PGL-04 `nodup(x)` 后接 `union(x,x)=x`；`union : set id -> set id -> set id` ⇒ x 是 `set id` |
| 4 | `carries` | `""` | `id` | PGL-06 `¬carries(p)`，`p ∈ Pg` ⇒ id；与 `fields/openf : id -> set id` 同参 |
| 5 | `adjudged` | `""` | `id -> id` | PGL-09 `adjudged(a,b)`，`a/b` 与 `sid(a)`（`id -> id`）同参 |
| 6 | `unresolved` | `""` | `id -> id` | PGL-09 `unresolved(a,b)` 同上 |
| 7 | `manifest` | `""` | `id -> id` | PGL-13 `manifest(m,bt)`；`bt` 与 `batch(bt)`（`id -> set id`）同参，`m` 被 `mset(m)`（`id -> set id`）取 |
| 8 | `checkpoint_red` | `""` | `set id` | PGL-14 `checkpoint_red(Pg)`，`Pg : set id`（依 M1 前情给的 `Pg : set id`） |
| 9 | `ckhead` | `""` | `id` | PGL-14 `ckhead(c1)`，`c1` 被 `ancestor(p,c)`（第二参 id）取 ⇒ id |
| 10 | `ckpt` | `""` | `id` | PGL-14 `ckpt(c)`，同上 |
| 11 | `control_page` | `""` | `id` | PGL-14 `control_page(p)`，`p ∈ Pg` ⇒ id |

`PGL-13` 里的 `ledger.control` 按 `id` 用（`bt ≠ ledger.control`），与 `ledger.control : id` 一致，本批未动。

---

## 二、逐条复算依据（本批自跑，不抄诊断）

全 `core/mathematical-model/` 逐名 grep（`grep -rn "\b<名>\b" ... --include=*.toml`，排除 `ledger.toml`）：

- `genesis`、`ancestor`、`nodup`、`carries`、`adjudged`、`checkpoint_red`、`ckhead`、`ckpt`、`control_page` —— **别册零命中**。
- `unresolved`、`manifest` —— 仅 `core/mathematical-model/_material/claims.toml` 的**人话条文**里各命中一次（PGL-09/PGL-13 的 claims 正文），**不是别册公式里的符号使用**。

即：11 条全部只在本册公式里被使用（`ledger.toml` 第 36／43／50／57／65／73 行），**没有一条需要停下来上报的跨册共用**。

---

## 三、一条一改、逐条探针（一条一填，填完跑 `--all --semantic`）

| 步 | 本条填入 | 后：ledger 未定 | 后：全库降级 | 红 | 其他册变动 |
|---:|---|---:|---:|---|---|
| — | （改前基线） | **6** | 33 | 0 | — |
| 1 | `genesis : id` | 6 | 33 | 0 | 无 |
| 2 | `ancestor : id -> id` | 6 | 33 | 0 | 无 |
| 3 | `nodup : set id` | **5**（PGL-04 清） | 33 | 0 | 无 |
| 4 | `carries : id` | **4**（PGL-06 清） | 33 | 0 | 无 |
| 5 | `adjudged : id -> id` | 4 | 33 | 0 | 无 |
| 6 | `unresolved : id -> id` | **3**（PGL-09 清） | 33 | 0 | 无 |
| 7 | `manifest : id -> id` | 3（PGL-13 仍卡 count，先卡 count 故不降） | 33 | 0 | 无 |
| 8 | `checkpoint_red : set id` | 3 | 33 | 0 | 无 |
| 9 | `ckhead : id` | 3 | 33 | 0 | 无 |
| 10 | `ckpt : id` | 3 | 33 | 0 | 无 |
| 11 | `control_page : id` | **2**（PGL-14 清） | 33 | 0 | 无 |

**零回滚**：11 步全绿、降级从未上升、除 ledger 外无任何一本 Lean 产物变字节。

改后 ledger 头注（原样）：`本册有 2 条公式定不了类型（首个：PGL-03：PGL-03: 类型对不上 id vs claim （count 的实参））`。
逐条取残余错误（引擎现算）：

```
PGL-03：PGL-03: 类型对不上 id vs claim （count 的实参）
PGL-13：PGL-13: 类型对不上 id vs claim （count 的实参）
```

两条都停在 `count`，**不是谓词面**。

---

## 四、「只补型不补 count」三分账

| 组合 | ledger 未定 | 来源 |
|---|---:|---|
| 只把 `count` 泛型化，不补谓词 | **6**（错误从 count 前移到谓词） | 主编排实测（本批未复跑——纪律禁碰 `count`） |
| 只补 11 条谓词签名（**本批**） | **2**（PGL-03、PGL-13） | 本批实跑，上表逐步记录 |
| 两者都做 | **0** | 主编排实测（待 L2 落地复验） |

结论：两半互不替代、可叠加；本批清的是「谓词」那一半，`count` 那一半原样留给 L2。

---

## 五、改前／改后 Lean 语义档（`python3 py/lean_sketch.py --all --semantic`）

改前（末行 JSON：`status ok`、`degraded 33`、`red []`）：

```
  语义档：开｜种类 18｜已定类型符号 587｜未定类型符号 23
  [PASS] agent-runtime｜公式 43｜降级 11｜语义 fallback｜398 行｜exit 0
  [PASS] anchor-algebra｜公式 9｜降级 0｜语义 typed｜99 行｜exit 0
  [PASS] blobstore｜公式 5｜降级 0｜语义 typed｜64 行｜exit 0
  [PASS] context｜公式 29｜降级 11｜语义 fallback｜285 行｜exit 0
  [PASS] evidence｜公式 5｜降级 0｜语义 typed｜65 行｜exit 0
  [PASS] evolution-control｜公式 8｜降级 0｜语义 typed｜95 行｜exit 0
  [PASS] intent｜公式 27｜降级 0｜语义 typed｜199 行｜exit 0
  [PASS] layer-boundary｜公式 25｜降级 0｜语义 typed｜180 行｜exit 0
  [PASS] lease｜公式 14｜降级 0｜语义 typed｜139 行｜exit 0
  [PASS] ledger｜公式 7｜降级 3｜语义 fallback｜98 行｜exit 0
  [PASS] memory｜公式 15｜降级 0｜语义 typed｜141 行｜exit 0
  [PASS] nameplate-registry｜公式 18｜降级 1｜语义 fallback｜147 行｜exit 0
  [PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed｜101 行｜exit 0
  [PASS] session-convergence｜公式 7｜降级 0｜语义 typed｜78 行｜exit 0
  [PASS] tide-transaction｜公式 38｜降级 7｜语义 fallback｜290 行｜exit 0
  共 15 本：绿 15、红 0
```

改后（末行 JSON：`status ok`、`degraded 33`、`red []`）：

```
  语义档：开｜种类 18｜已定类型符号 598｜未定类型符号 12
  [PASS] agent-runtime｜公式 43｜降级 11｜语义 fallback｜398 行｜exit 0
  [PASS] anchor-algebra｜公式 9｜降级 0｜语义 typed｜99 行｜exit 0
  [PASS] blobstore｜公式 5｜降级 0｜语义 typed｜64 行｜exit 0
  [PASS] context｜公式 29｜降级 11｜语义 fallback｜285 行｜exit 0
  [PASS] evidence｜公式 5｜降级 0｜语义 typed｜65 行｜exit 0
  [PASS] evolution-control｜公式 8｜降级 0｜语义 typed｜95 行｜exit 0
  [PASS] intent｜公式 27｜降级 0｜语义 typed｜199 行｜exit 0
  [PASS] layer-boundary｜公式 25｜降级 0｜语义 typed｜180 行｜exit 0
  [PASS] lease｜公式 14｜降级 0｜语义 typed｜139 行｜exit 0
  [PASS] ledger｜公式 7｜降级 3｜语义 fallback｜98 行｜exit 0
  [PASS] memory｜公式 15｜降级 0｜语义 typed｜141 行｜exit 0
  [PASS] nameplate-registry｜公式 18｜降级 1｜语义 fallback｜147 行｜exit 0
  [PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed｜101 行｜exit 0
  [PASS] session-convergence｜公式 7｜降级 0｜语义 typed｜78 行｜exit 0
  [PASS] tide-transaction｜公式 38｜降级 7｜语义 fallback｜290 行｜exit 0
  共 15 本：绿 15、红 0
```

读数（只列变动面）：已定类型符号 **587 → 598（+11）**、未定类型符号 **23 → 12（−11）**、降级 **33 → 33（不增）**、typed 书仍是 10 本、fallback 书仍是 5 本（ledger 在列，**未转 typed**）。

---

## 六、其余 14 本逐字节零差异

改前把 `generated/lean/*.lean` 拷到仓外，改后逐本 `diff -q`：

```
SAME agent-runtime.lean
SAME anchor-algebra.lean
SAME blobstore.lean
SAME context.lean
SAME evidence.lean
SAME evolution-control.lean
SAME intent.lean
SAME layer-boundary.lean
SAME lease.lean
DIFF ledger.lean
SAME memory.lean
SAME nameplate-registry.lean
SAME roundtrip-closure.lean
SAME session-convergence.lean
SAME tide-transaction.lean
```

只有 `ledger.lean` 变，且**只变了头注那句计数**（`6 条 → 2 条`），公式体逐字节不动：

```diff
-  语义档：开；本册有 6 条公式定不了类型（首个：PGL-03：…），整册退旧译法；…
+  语义档：开；本册有 2 条公式定不了类型（首个：PGL-03：…），整册退旧译法；…
```

含 10 本已 `typed` 书在内的其余 14 本零差异，说明签名没有填宽、没有溢出到别册。

---

## 七、四门读数（原样）

- `py/derive_check.py`：`{"status":"ok","detail":{"edges":198,"red":0,"yellow_decided":198,"yellow_undetermined":0}}`
- `py/witness.py`：`夹具 726 条，755/755 项通过`；`{"status":"ok","detail":{"cases":726,"failed":[]}}`
- `py/symbols.py`：`{"status":"ok","detail":{"formulas":262,"symbols":565,"rows":610,"variables":136,"missing_in_table":[],"arity_conflict":0,"problems":[]}}`
- `py/signoff.py check --delegate … --actor d`：`151/151 项通过`；台账 261 行、代签 16 笔、`drift` 无问题。

---

## 八、`py/gates.py`（只跑一次，原样尾部）

```
  [PASS] 裁定
  [FAIL] 证书  ← ✅ 人签条目证据齐备（0 条欠账、0 条被证伪）
  ...
  [FAIL] 自报  ← {"tool":"guide","status":"reject","detail":["AGENTS.md 陈旧或被手改（重渲 diff 非零）…"]}
  ...
  [FAIL] 执法登记  ← {"tool":"enforcement-registry","status":"reject","detail":{"problems":["门禁台账过旧：最新行 commit 8bead16a8518 ≠ HEAD 1ad77857c643——在 HEAD 干净树上重跑 py/gates.py"]}}
  ...
  29 道门：26/29 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书", "自报", "执法登记"]}}
```

三红均为**基线既有、与本批无关**：

- `证书`＝本机 Lean 证明环境缺件（输出行本身是 ✅ `0 条欠账、0 条被证伪`），照 COV4 报告同形。
- `自报`＝`AGENTS.md` 在基底 HEAD 上已陈旧：在**干净 HEAD 检出的临时工作树**里原样重渲 `py/guide.py --agents`，`diff` 非零，**基底即红**。
- `执法登记`＝台账最新行 commit `8bead16` ≠ 基底 HEAD `1ad7785`（HEAD 前移后未重跑），同上批报告同形。

本批**没有新增红门**。

---

## 九、代签（内容类 E1，RUL sign-mandate / drift-attribution）

- 证据包：`generated/model/signoff-evidence-packets/m1-ledger-sig.json`｜包哈希 **`ph:cba9e53b52e6f959`**｜证据摘要 `ed:9f575ea50e1d19a4`。
- 七件：见证双向（受影响 6 条公式 PGL-03/04/06/09/13/14，正反例齐全且全跑绿）／推导反例（波及 6 边、红 0，3 根公式不适用、3 边夹具不足记黄）／语义档（降级 33，不增）／身份波（262/262 稳定，无变更）／语义差（11 条逐条列出）／期望假（13 条负例全过）／潮汐闭合（本批无删除，不要求）。`missing` 空。
- 命令：
  ```
  env PYTHONPATH=py python3 py/signoff.py sign ph:cba9e53b52e6f959 \
    --delegate m:b52f906d5e9018e0 --actor d \
    --reason "M1 账册谓词补型 11 条：ledger 未定类型 6→2（余 PGL-03/13 卡 count，另立 L2）；降级 33→33 不增；其余 14 本 Lean 产物逐字节零差"
  ```
- 落账 `delegated_signed`（tier E1、disposition evidence、用次 **16/500**、prev `ph:c07dafc9…`）。
- **漂移归因**：本批不改表达式，公式身份 262/262 稳定；`signoff.py check` 报 `drift` 问题零、`drift_attributed` 计数不变（3），**没有需要新落 `drift_attributed` 的漂移**。

---

## 十、改动清单与边界

- 改：`core/law/signature.toml` —— **22 行（11 个 `type` 值）**，仅此。
- 副产物：`generated/lean/ledger.lean`（头注计数随跑更新）、`generated/model/signoff-evidence-packets/m1-ledger-sig.json`（新）、`core/law/signoffs.ndjson`（追加 1 行代签）。
- **未动**：任何 `core/mathematical-model/*.toml` 公式语句、`count`、`declared`、`core/law/sorts.toml`、`core/law/terms.toml`、`py/` 全部。
- **未 merge**；收工 `close --base master`。

---

## 十一、收口闸 `python3 py/taskbook.py close --base master`（原样：4/7 红，只核验不合并）

```
✓ 泄漏筛（report-only）……没有考题件清单（无考题面可对，泄漏筛无对象）
✓ commit 信息含批号/规范前缀——前缀「docs」＋批号描述在位＋主题行合固定模板
✓ 预测面对账（report-only 不阻塞）——本单无预测面
✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件
✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名（test_*.py）
✗ gates 两趟对照（第二趟不劣于基线红名单）——第二趟比基线多红：证书（不在差分带适用范围）
✗ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——AGENTS.md 重渲后与提交里那件不同
── 合计：4/7 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "reject", "detail": {"failed": 4, …}}
```

四条红的性质（都不是本批引入）：

1. **前两条「没有考题件」**：本批是纯数据补型（只改 `signature.toml` 的 11 个 `type` 值），按单不给考题件——差分带里没有 `runtime/tests/test_*.py`／`runtime/proofs/**`／`experiments/rigs/**/test_*.py`，机械判红。这与「改了引擎／公式就该带考题」是同一面规矩，纯数据批天然不适用。
2. **gates 两趟对照**：两趟红名单都是 `证书／自报／执法登记`，本批**零新增**；报红是因为对照基线取自台账最后一行（`commit=d57bb96b`，名单 `聊天口／执法登记`），`证书` 不在该旧名单里。同样是「台账基线比 HEAD 旧」的既有现象。
3. **补笔检查**：`AGENTS.md` 在**基底 HEAD 上已陈旧**（已在干净 HEAD 临时工作树实测：`py/guide.py --agents` 重渲 `diff` 非零）。本批按边界不重渲 `AGENTS.md`（叙述面与 M1 无关，重渲会把一大批陈旧内容卷进本批）。

---

## 十二、给人看的一句话

**账册 7 条公式里 6 条定不了类型，本批把「谓词签名空槽」这半边清完了（6→2）；剩下 2 条（PGL-03、PGL-13）死在 `count` 是单态，得等 L2 把 `count` 泛型化，那才是「ledger 修好」。别的 14 本书一个字节都没动。**
