# L1 最小泛型（`set *` 元素通配）施工报告

> 工作树：`sihankor-wt-l1-minigen`｜分支：`law/minimal-generic`｜租约：`ls-61d526dbb05c658f`｜基底：`master`（施工点 `f21e382`，master 同期树为 `1ad7785`，本批不 merge）
> 授权：用户 2026-12-03 拍板「只做最小泛型，不做完整参数化类型」。本批只做 `set *` 元素通配，别的符号一律不动。

---

## 〇、结论先行

| 读数 | 改造前 | 改造后 | 判定 |
|---|---:|---:|---|
| `lean_sketch --all --semantic` | 15 本绿、红 0 | **15 本绿、红 0** | 不新增红 ✅ |
| 总降级 | **33** | **31** | 下降 ✅（AGT-27 混排升格，−2） |
| 未定类型公式 | **20** | **19** | 下降 ✅（AGT-27 转真类型，−1） |
| `engine_disagreement` | 0 | **0** | ✅ |
| 翻成 typed 的书 | — | **0 本** | 如实报：没有书整册翻绿 |
| 不用 `set *` 的书逐字节 | — | **12/14 件同**（ ledger 新册不参与） | ✅ |

四条命门负例全部真跑见红（数字当集合、id 当集合、返回位写 `*` 装载即拒、单个 content 传 `declared`）；两条正例（`set id`／`set claim` 集合）放行。**

**一句话**：`set *` 已按三条限制落地并全绿；它让 `count` 能数任意元素种类的集合。但**没有一本书因此整册翻绿**——剩下的未定公式卡的是别的符号（ledger 的 6 个空缺签名、`edge.all`、`spec`／`gate` 等），按工单「别的符号一律不动」本批不碰。这也是未定只从 20 降到 19 的原因，不是实现没生效。

---

## 一、改了哪些（逐件）

### 1. 法源：签名与口径

- `core/law/signature.toml`
  - `count`：`set claim -> count` → **`set * -> count`**
  - `declared`：`set content` → **`set *`**
  - 其余符号**一字未动**（`gate`／`spec`／`object_state` 等按工单不碰）。
- `core/law/sorts.toml` 头注新增「元素通配 `set *`」段：语义＋三条限制＋发射口径＋未落定默认 claim 的理由。`[[sort]]` 与闭集装载一字未改。

### 2. 引擎：`py/lean_sketch.py`

1. **语法/装载**：类型串词法加 `*`；`*` 只许出现在 `set` 的直接参数位，装载成 `Ty("set", (WILD,))`。
   - 返回位写 `*`（`set * -> set *`）→ 装载即拒；
   - 裸用 `*`（`* -> count`）→ 拒；
   - 其它构造子／更深层 set（`prod * content`、`set (set *)`）→ 拒。
2. **合一**：新增 `Inferencer.unify_arg`——期待 `set *`、实得任何 `set X` → 放行；实得 `count`／`id`／`content`／数字等非集合 → `Unresolved`（红）。元素变量全式推完仍未落定时默认 `claim`，只为保住「自由变量原来被窄签名钉住」的既有读数（否则 LSE-06 的 `active_leases` 会掉出种类、lease 整册退化）。
3. **发射**：按**每本书的实际使用**决定 Lean 形状——
   - 全册只有一种元素实例化 → 特化（如 `count : List SClaim → Nat`，与旧输出逐字节同）；
   - 多种 / 未落定 → 隐式类型参数（`count : {α : Type} → List α → Nat`）。
   这样 intent／lease／memory 等 10 本 typed 书生成物不变。
4. **整册 fallback 的混排升格**：原先只升格「靠 id→content coercion 定型」的公式；现扩为「coercion **或**靠 `set *` 定型」的公式（仍住 `Coerced` 命名空间，与 U 侧隔离）。**这是总降级 33→31 的唯一来源**：agent-runtime 的 `AGT-27`（`count(impls(w))`，`impls : id -> set id`）由不可译变可译并升格，少 2 处桩降级。

### 3. 自证负例（随 `--semantic` 每次真跑）

`selftest_type_layer` 新增：
- 好式：`st_countw(st_set(a)) ≥ 0`、`st_declw(st_set(a))`；
- 坏式：`st_countw(42)`、`st_countw(st_idv)`、`st_declw(st_contentv)`；
- 装载负例：返回位 `*`、裸 `*`、`prod * content`、`set (set *)`。
每次跑 Lean 语义档先过这一关；现报「坏式七条＋装载负例四条全被杀、好式 Lean 真接受」。
另有收口考题 `experiments/rigs/l1-minigen/test_l1_minigen.py`（4 例：签名装载／集合放行／非集合拒／装载负例），真跑绿。

---

## 二、四条命门负例（真实输出）

命令：`env PYTHONPATH=py python3 experiments/rigs/l1-minigen/negatives.py`（退出码 0）

```
== 合一负例／正例（真跑 Inferencer）==
  [RED ] 数字当集合传：count(42) ≥ 0 —— L1-NEG: `count` 的实参要是集合（set *），实为数字／有序量 （count 的实参）
  [RED ] id 值当集合传：count(neg_id) ≥ 0 —— L1-NEG: `count` 的实参要是集合（set *），实为 id （count 的实参）
  [RED ] 单个 content 值当集合传：declared(neg_content) —— L1-NEG: `declared` 的实参要是集合（set *），实为 content （declared 的实参）
  [OK  ] 任意元素集合：set id：count(neg_set_id) ≥ 0
  [OK  ] 任意元素集合：set claim：declared(neg_set_claim)
== 装载负例（真跑 parse_sig_type）==
  [RED ] 返回位写 *：set * -> set * —— 函数 `neg_sig` 的返回位不许写 `*`（通配只许在参数位的 `set *`）
  [RED ] 裸用 *：* -> count —— 类型串 `* -> count`：`*` 只许紧跟 `set` 写在参数位（写成 `set *`），不许裸用或进其它构造子
  [RED ] prod 里写 *：prod * content -> count —— 类型串 `prod * content -> count`：`*` 只许紧跟 `set` 写在参数位（写成 `set *`），不许裸用或进其它构造子
  [RED ] 嵌在更深层 set 里：set (set *) -> count —— 符号 `neg_sig` 的 `*` 只许写成参数位的 `set *`（不许裸用、不许嵌在其它构造子或更深层 set 里）

OK：四条合一负例全红、两条正例全过、四条装载负例全拒
```

---

## 三、Lean 语义档读数（真实输出）

命令：`env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 py/lean_sketch.py --all --semantic`

```
  Lean：Lean (version 4.35.0, arm64-apple-darwin24.6.0, ...)
  语义档：开｜种类 18｜已定类型符号 587｜未定类型符号 23
  [SELFTEST] 通过：坏式七条被杀（含集合位给计数、set * 收非集合、返回位/裸用/其它构造子写 *）、好式（…＋set *）Lean 真接受
  [PASS] agent-runtime｜公式 43｜降级 9｜语义 fallback｜396 行｜exit 0
  [PASS] context｜公式 29｜降级 11｜语义 fallback｜286 行｜exit 0
  [PASS] ledger｜公式 7｜降级 3｜语义 fallback｜98 行｜exit 0
  [PASS] nameplate-registry｜公式 18｜降级 1｜语义 fallback｜147 行｜exit 0
  [PASS] tide-transaction｜公式 38｜降级 7｜语义 fallback｜290 行｜exit 0
  …（另 10 本 typed，降级 0）
  共 15 本：绿 15、红 0｜总耗时 5.91s
  引擎/Lean 判定不一致 0 条（无）
```

总降级 **33 → 31**（fallback 五本：agent-runtime 9、context 11、ledger 3、nameplate 1、tide 7）。

### 五本 fallback 书逐本剩余（未定公式＝整册仍退旧译法的原因）

| 书 | 未定公式（前→后） | 剩余卡点 | 降级（前→后） |
|---|---:|---|---:|
| ledger | 6 → **6** | `genesis`／`nodup`／`carries`／`unresolved`／`manifest`／`checkpoint_red` 六个**空缺签名**；count 已不卡 | 3 → **3** |
| context | 2 → **2** | `CTX-14 declared(budget(a))`（count 不是集合，**按本批负例口径应红**）＋`CTX-16 unit_budget` | 11 → **11** |
| nameplate-registry | 6 → **6** | `spec`×4／`needs_human`／`gate`（本批不动） | 1 → **1** |
| agent-runtime | 5 → **4** | AGT-27 已修；剩 `AGT-13`／`AGT-15`／`AGT-19`／`AGT-21`（ref／declared_effect／evidence／invoked） | 11 → **9** |
| tide-transaction | 1 → **1** | THM-01 过 `count` 后暴露 `edge.all(G)`（`set id` 传给 `id` 参数） | 7 → **7** |
| **合计未定** | **20 → 19** | | **33 → 31** |

**没有书翻成 typed**：五本 fallback 的剩余卡点都不是 `count`／`declared` 的元素通配问题。

---

## 四、逐字节回归闸

工单给的 `experiments/rigs/generic-baseline/lean/`（G2）**钉在旧基底 `5397990`**，与本批基底 `f21e382` 已不同：14 件每件至少多一行 i2b 新增的「引擎/Lean 判定不一致」头注，fallback 书另因后续签名批再变——**G2 原件不能直接当本批的改造前基线**。故按同一口径在当前基底重取：`git archive f21e382` 到临时树、真跑 `lean_sketch --all --semantic`，再逐件 `cmp`。脚本：`experiments/rigs/l1-minigen/check_baseline.sh`（新册 ledger 不参与）。

真实输出：

```
  [变·用 set *，允许] agent-runtime
  [同] anchor-algebra
  [同] blobstore
  [变·用 set *，允许] context
  [同] evidence
  [同] evolution-control
  [同] intent
  [同] layer-boundary
  [同] lease
  [同] memory
  [同] nameplate-registry
  [同] roundtrip-closure
  [同] session-convergence
  [同] tide-transaction
== 结果：相同 12 件，变化 2 件（违规 0 件）==
OK：不用 `set *` 的书逐字节不变
```

- 变的 2 本都用了 `set *`：agent-runtime（AGT-27 升格＋错误数 5→4）、context（declared 相关两条公式升格，行数 285→286，降级不变）。
- **不用 `count(`／`declared(` 的 11 本全部逐字节同**，nameplate-registry 也在内。

---

## 五、其它门（真实读数）

| 门 | 读数 |
|---|---|
| `py/derive_check.py` | **198 边／红 0／判不了 0**，15 本整册模型全 `ok` |
| `py/witness.py` | **726 条夹具，755/755 项通过** |
| `py/symbols.py` | **status ok**；arity 冲突 0、缺表 0；8 条黄（其中 expr-gap 12 条仍列 count／declared：`GAP_DECISIONS` 只许 `not_split`，本批未改台账） |
| `py/signoff.py check` | **151/151**；台账 `delegated_signed` 16（用次 16/500） |
| `py/gates.py` | **28/29 绿**；唯一红＝「证书」的 `CONV-07`／`CONV-01` 两条 **环境缺件**（`lean/analysis/.lake/packages/mathlib` 未装配，`env_missing`，非证明失败），本批前基线同形（i1／i2b 报告均记此红）；未用 `--no-verify` |
| `taskbook close --base master` | **6/7 绿**；唯一红＝gates 对照里的「证书」环境缺件（同上）；考题件 `test_l1_minigen.py` 实跑 4/4 绿 |
| close 泄漏筛（report-only） | 命中 37 处，全部是本题自证字面量在 `REPORT-l1-minigen.md`／`negatives.py`／`lean_sketch.py` 里的正常回声（不是基准考题泄漏），不拦截 |

签核（内容类走代签）：
- 证据包 `ph:3d01c7f6369285f8`（E1，证据摘要 `ed:55fd1c3f8c9510dc`），七件全过：`witness_bidirectional`／`derive_counterexample`／`lean_semantic`（降级 31）／`identity_wave`／`semantic_diff`（2 项符号变更）／`expected_false`／`tide_closure`（本批无删除，不要求）。
- 命令：`env PYTHONPATH=py python3 py/signoff.py sign ph:3d01c7f6369285f8 --delegate m:b52f906d5e9018e0 --actor d --reason "…"`
- 返回：`已落 delegated_signed：ph:3d01c7f6369285f8｜代签者 d｜授权 m:b52f906d5e9018e0（principal moc）｜用次 16/500`。

---

## 六、边界与偏差（如实报）

1. **没有书翻绿**：`set *` 只解决「集合元素种类」这一层；ledger 的 6 个空缺签名、context 的 `unit_budget`、nameplate 的 `spec`／`gate`、tide 的 `edge.all`、agent-runtime 的 `declared_effect`／`invoked` 等都不是本批授权面。工单要求「别的符号一律不动」，故不做。若要让 ledger 翻绿，需另批补那 6 个签名（本批不越界）。
2. **降级 −2 的归因**：来源可机械定位到 agent-runtime 的 `AGT-27`（`count(impls(w))` 由不可译变可译，少 `uGe`／`uLe` 两处桩）。但本批同时动了「合一」与「整册 fallback 的混排升格」两处代码，严格按 AGENTS 效果归因分级，**同批多变量一律标 confounded**；单变量隔离证据只有「AGT-27 的 2 处降级」这一条定位，不外推到其它书。
3. **未定 20→19 而不是更多**：`PGL-03`／`PGL-13` 的 `count` 已通过，但同两条公式随后卡在 `genesis`／`manifest`（空缺签名），仍未定；`THM-01` 的 `count` 已通过，随后卡在 `edge.all(G)`。这与 G1 规格／G3 探针的结论一致：泛型本身不产生整册翻绿。
4. **默认 claim**：`set *` 的元素变量全式推完仍未落定时落 `claim`（不是把 `*` 当 claim），为保住 `active_leases` 这类唯一线索不被放宽后丢失；口径已写进 `sorts.toml` 头注。
5. **G2 基线已过期**：见 §四；本批用 `git archive f21e382` 重取改造前基线，原 G2 目录未改（属另一分支物料），建议父会话在 L2 前把 G2 基线刷到当前 master。
6. **未 merge**：按纪律只提交到 `law/minimal-generic`，关闭走 `--base master`。
7. **总门禁 28/29**：唯一红「证书」是 `CONV-07`／`CONV-01` 的 mathlib 环境缺件（`lean/analysis/.lake/packages/mathlib` 不在），不是本批引入；原样记在 `experiments/rigs/l1-minigen/gates.log`。
8. **收口闸 6/7**：唯一红是 gates 对照的同一「证书」环境缺件；考题实跑、补笔、commit 前缀、泄漏筛（report-only）全绿。close 只核验、不合并，未 merge。

---

## 七、复现命令

```bash
cd /Users/moc/workspaces/SiAgent/sihankor-wt-l1-minigen
env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 py/lean_sketch.py --all --semantic
env PYTHONPATH=py python3 experiments/rigs/l1-minigen/negatives.py
bash experiments/rigs/l1-minigen/check_baseline.sh
env PYTHONPATH=py python3 py/derive_check.py
env PYTHONPATH=py python3 py/witness.py
env PYTHONPATH=py python3 py/symbols.py
```
