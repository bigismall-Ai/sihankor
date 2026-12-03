# N2 context／nameplate 收口施工报告

> 工作树 `sihankor-wt-n2-ctx-npl`｜分支 `law/ctx-npl-close`｜租约 `ls-0ca1a0911533ddd6`｜基底 `master@2f14016d`（已含 L1＋L2）
> 依据：`REPORT-cov3.md` §四＋总编排 2026-12-04 裁定（`kind_of` 取 `id`）；`SPEC-generic-types.md` §九 B1（`reg` 登记为 `set claim`）。

## 〇、结论先行

1. **两本都翻 typed**：context（CTX-16 清）、nameplate-registry（NPL-06 清）。typed 书 **12 → 14**，fallback 书 **3 → 1**（只剩 agent-runtime，N1 在管）。
2. **降级 18 → 8**（context 10→0；nameplate 0→0；agent-runtime 8→8 未动）。
3. **未定公式 5 → 3**（余 agent-runtime 的 AGT-15／AGT-19／AGT-21 三条，N1 在管）。父令括号里也写「三条」，故「→2」应是笔误；本批不动 agent-runtime，实测就是 3。
4. **其余 13 本生成物逐字节不变**（含 ledger／tide／intent／lease／memory／roundtrip／agent-runtime）。
5. 推导 **198 边、红 0、判不了 0**；见证 **755/755**；符号门 `arity_conflict 0`；签核 **151/151**；`py/gates.py` 跑一次 **27/29**（两红为环境／台账时序既有项，§九逐条说清）；`taskbook close --base master` **3/7 红**（与 L2 同口径的结构性红，§九-2）。
6. **身份波 0 条**：公式表达式、公理上下文、`derived_from` 一字未动，262/262 身份稳定，故 `rebases` 无 `[[rebase]]` 行可报；申报件写明原因（§七）。

---

## 一、前因后果（给不看细节的人）

- **为什么开始**：类型覆盖率收口到最后，context 与 nameplate 各剩 1 条「定不了类型」的公式。这两条不是引擎缺口，而是两处口径没落：`kind_of` 返回的种类是「集合」还是「编号」，以及自由变量 `reg` 的种类由谁登记。
- **干了什么**：①把 `kind_of` 的类型从 `content -> set content` 改成 `content -> id`；②在 `signature.toml` 的 `[[freevar]]` 预登记 `reg = set claim`。两次各提交一次、各跑一次读数，便于归因。
- **结果如何**：两本整册出真类型（Lean 全册 exit 0），其余 13 本生成物一字未变；降级与未定都只降不升。
- **下一步**：只剩 agent-runtime 三条（字段语义／取证来源／设备位），归 N1；本支不 merge，`close --base master`。

---

## 二、改动一：context —— `kind_of : content -> id`（CTX-16 第一层）

**病根**：`kind_of : content -> set content`（stable），而 `unit_budget : id -> count` 要 `id`，于是 `unit_budget(kind_of(s))` 报 `set(content) vs id`。这是种类对齐，不是泛型缺口。

**改法**：`core/law/signature.toml` 的 `kind_of` 行 `type` 改为 `content -> id`，note 记依据与裁定。

**依据**：`REPORT-cov3.md` §四已判「`kind_of` 取 `id`（故 `unit_budget : id -> count`）」，并写明「若兄弟片取了另一头，由总编排按降级数裁」；本编排裁定：取 `id`。

### 2-1 三处用法实测（全过）

`rg -n 'kind_of' core/mathematical-model/context.toml` 只有三处：

```
111:expression = "selected(s, t) → declared(kind_of(s))"                                  ← CTX-15
119:expression = "(inlined(s) → tokens(s) ≤ unit_budget(kind_of(s))) ∧ (tokens(s) > unit_budget(kind_of(s)) → pointer(s) ∧ resolvable(ref(s)))"
                                                                                          ← CTX-16
167:expression = "(inline(a, s) ∧ declared(kind_of(s)) → appears(render(a), text(s))) ∧ (inline(a, s) ∧ ¬declared(kind_of(s)) → rejected(a, s))"
                                                                                          ← CTX-22
```

> 注：父令写「CTX-15／CTX-17 的 `declared(kind_of(s))`」，实际第三处是 **CTX-22**；CTX-17 是 `payload_hash`，不含 `kind_of`。以机器 grep 为准。

生成物出真类型（`generated/lean/context.lean`，Lean exit 0）：

```
axiom declared : {α : Type} → α → Prop          -- declared 泛型含 id
axiom kind_of : SContent → SId                   -- 取 id
axiom unit_budget : SId → Nat                    -- 要 id

F_CTX_15 (s : SContent) (t : Nat) : selected s t → declared (kind_of s)
F_CTX_16 (s : SContent) : (inlined s → (tokens s) ≤ (unit_budget (kind_of s)))
                          ∧ ((tokens s) > (unit_budget (kind_of s)) → pointer s ∧ resolvable (ref s))
F_CTX_22 (a : SId) (s : SContent) : ((u_inline a s ∧ declared (kind_of s)) → appears (render a) (text s))
                          ∧ ((u_inline a s ∧ ¬declared (kind_of s)) → rejected a s)
```

三处全部通过类型检查，且 `unit_budget(kind_of(s))` 两端都是 `SId`。

---

## 三、改动二：nameplate —— `reg` 预登记为 `set claim`（NPL-06）

**病根**：`dedup = gate(reg) ∧ audit.run(tide.process)` 里的 `reg` 是自由变量。今天能过，全靠 `gate : claim -> claim` 的窄签名副作用把它偷偷钉成 `claim`（G1 §九 B1 点名的假绿形态）；`gate` 泛型后它悬空。

**改法**：`core/law/signature.toml` 的 `[[freevar]]` 段新增一行（`active_leases` 之后）：

```toml
[[freevar]]
name = "reg"
type = "set claim"
note = "N2 收口：登记册（NPL-06 的 gate 操作数）。G1 设计书 §九 B1 明定 reg 登记为 set claim；原由 `gate : claim -> claim` 的窄签名副作用钉住，gate 泛型后必须显式登记。"
```

**纪律**：不改公式、不改 `gate`、不放宽任何 bound。

**生成物**（`generated/lean/nameplate-registry.lean`，Lean exit 0）：

```
axiom gate : {α : Type} → α → SClaim
F_NPL_06 (dedup : SClaim) (reg : List SClaim) : (Eq dedup (gate reg)) ∧ audit.run tide.process
```

`reg` 现在是显式参数 `List SClaim`，不再靠 `gate` 的窄签名钉住。

### 3-1 `reg` 用法深查（只有这一处）

```
$ rg -n '\breg\b' core/mathematical-model
core/mathematical-model/nameplate-registry.toml:48:expression = "dedup = gate(reg) ∧ audit.run(tide.process)"
```

- 模型书里只有 NPL-06 这一处公式用法。
- `py/witness/nameplate-registry.toml` 与 `py/witness/book-model/nameplate-registry.toml` 里的 `reg = "reg"`／`gate(reg)` 是**同一条 NPL-06 的夹具赋值**，不是第二处语义用法。
- `signature.toml` 里没有 `[[symbol]] name = "reg"` 的行；本次新增的是 `[[freevar]]`，不占符号表。

结论：**`reg` 只此一处**，未触发「停下报我」条件。

---

## 四、逐本读数（改前 → 改后）

| 书 | 语义档 | 降级 | 未定公式 |
|---|---|---|---|
| agent-runtime | fallback → fallback | 8 → 8 | 3 → 3（AGT-15／AGT-19／AGT-21，N1 在管） |
| **context** | **fallback → typed** | **10 → 0** | **1 → 0（CTX-16）** |
| **nameplate-registry** | **fallback → typed** | **0 → 0** | **1 → 0（NPL-06）** |
| 其余 12 本 | typed → typed | 0 → 0 | 0 → 0 |
| **合计** | typed 12→14／fallback 3→1 | **18 → 8** | **5 → 3** |

---

## 五、其余 13 本逐字节不变（机器哈希对表）

基线（`2f14016d`）与收口后对 `generated/lean/*.lean` 取 sha256 逐行 diff，**只有两行变化**（context／nameplate-registry），其余 13 本完全相同：

```
$ diff lean-before.sha256 lean-final.sha256
3d2
< 25447a58…  generated/lean/nameplate-registry.lean
6a6
> 75541baa…  generated/lean/context.lean
9d8
< 90bfed48…  generated/lean/context.lean
13a13
> cb6b3a57…  generated/lean/nameplate-registry.lean
```

逐字节不变的 13 本：`agent-runtime`、`anchor-algebra`、`blobstore`、`evidence`、`evolution-control`、`intent`、`layer-boundary`、`lease`、`ledger`、`memory`、`roundtrip-closure`、`session-convergence`、`tide-transaction`。其中 ledger／tide／intent／lease／memory／roundtrip 六个重点本全部在列。

提交清单 `git diff --stat 2f14016d..HEAD -- generated/lean` 也只列：

```
generated/lean/context.lean
generated/lean/nameplate-registry.lean
```

---

## 六、验收命令与真实输出

### 6-1 Lean 语义档（`py/lean_sketch.py --all --semantic`）

```
  [PASS] agent-runtime｜公式 43｜降级 8｜语义 fallback｜395 行｜exit 0
  [PASS] anchor-algebra｜公式 9｜降级 0｜语义 typed｜99 行｜exit 0
  [PASS] blobstore｜公式 5｜降级 0｜语义 typed｜64 行｜exit 0
  [PASS] context｜公式 29｜降级 0｜语义 typed｜228 行｜exit 0
  [PASS] evidence｜公式 5｜降级 0｜语义 typed｜65 行｜exit 0
  [PASS] evolution-control｜公式 8｜降级 0｜语义 typed｜95 行｜exit 0
  [PASS] intent｜公式 27｜降级 0｜语义 typed｜199 行｜exit 0
  [PASS] layer-boundary｜公式 25｜降级 0｜语义 typed｜180 行｜exit 0
  [PASS] lease｜公式 14｜降级 0｜语义 typed｜139 行｜exit 0
  [PASS] ledger｜公式 7｜降级 0｜语义 typed｜81 行｜exit 0
  [PASS] memory｜公式 15｜降级 0｜语义 typed｜141 行｜exit 0
  [PASS] nameplate-registry｜公式 18｜降级 0｜语义 typed｜137 行｜exit 0
  [PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed｜101 行｜exit 0
  [PASS] session-convergence｜公式 7｜降级 0｜语义 typed｜78 行｜exit 0
  [PASS] tide-transaction｜公式 38｜降级 0｜语义 typed｜254 行｜exit 0
  共 15 本：绿 15、红 0｜总耗时 5.38s
  引擎/Lean 判定不一致 0 条（无）
```

末行 JSON：`"degraded": 8`、`"typed_books": 14 本`、`"fallback_books": ["agent-runtime"]`、`"red": []`、`"engine_disagreement_count": 0`。

### 6-2 四数报账（`py/four_numbers.py`）

```
形状：262/262 条公式通过 θ 骨架类型检查（15/15 本书绿）
双向见证：262/262 条公式正反夹具齐备（只有正例 0、只有反例 0）
推导边：198 条｜红 0｜已判定 198｜判不了 0
语义降级：8 处（--semantic）
欠账三态：绿（绿 8｜黄 0｜红 0）
```

### 6-3 符号门／推导门／见证门

```
symbols: status ok｜rows 610｜arity_conflict 0｜double_read 0｜missing_in_table []
derive-check: status ok｜edges 198｜red 0｜yellow_decided 198｜yellow_undetermined 0
witness: 夹具 726 条，755/755 项通过｜failed []
```

### 6-4 签核门（`py/signoff.py check`）

```
151/151 项通过
⚠ 代签授权 1 张有效（m:b52f906d5e9018e0：d 可代 E1/E2，至 2027-03-02，已用 18/500）
```

---

## 七、身份波与 rebase 申报

- 机器对表：`before`（基线条目）与 `after`（收口后）的 262 条公式身份 **changed = 0**，`identities_stable = 262`。
- 原因：`si:` 身份只由「公式表达式＋公理上下文＋上游身份」派生（`py/tide_poc.py::derive_identity`）。本批只改签名表 `type` 与新增 `[[freevar]]`，公式表达式／`axiom_context`／`derived_from` 一字未动，所以身份不动。
- 申报件：`core/law/rebases/ctx-npl-close.toml`——写明两处改动依据、身份波 0 条、无 `[[rebase]]` 行；先例＝`i2b-evidence-split.toml`「符号表 type 改动不改公式身份，不在本件申报」与 H3／M1 报告同口径。
- 证据包第四件 `identity_wave` 实测 `{"changed": [], "missing": [], "ok": true}`。
- 诚实边界：signoff 快照的变更面是 facts／symbols／sorts／terms；`[[freevar]]` **不在**该面内（L2 的 `active_leases` 同）。故证据包的 `changes` 只列 `symbols:kind_of`，`reg` 由申报件与 Lean 读数（`reg : List SClaim`）背书。

---

## 八、签核（内容类 E1，机器证据包＋代签）

```
证据包：ph:594bf300c92e6b6e｜摘要 ed:942879192d0fe40b｜文件 generated/model/signoff-evidence-packets/ctx-npl-close.json
七件全过、missing 空：
  见证双向（CTX-15／CTX-16／CTX-22 正反齐、现算绿）／
  推导反例（扫描 5 边、红 0）／
  语义档（降级 8，typed 14）／
  身份波（changed 0）／
  语义差（符号 kind_of：type 从 'content -> set content' 改成 'content -> id'）／
  期望假（4 条）／
  潮汐闭合（无删除，不要求）

py/signoff.py sign ph:594bf300c92e6b6e --delegate m:b52f906d5e9018e0 --actor d
→ delegated_signed｜代签者 d｜授权 m:b52f906d5e9018e0（principal moc）｜用次 18/500｜prev ph:cba9e53b52e6f959
```

---

## 九、总门禁（`py/gates.py`，一次，干净树 HEAD `5e5da47`）

```
[PASS] 自检 … [PASS] 接门（其余 27 道）
[FAIL] 证书      ← CONV-07／CONV-01 环境缺件：mathlib 包未装配（lean/analysis/.lake/packages/mathlib 不在；未验，非证明失败）
[FAIL] 执法登记  ← 门禁台账过旧：最新行 commit 55baf5fd94c0 ≠ HEAD 5e5da47ed8f6——门禁自己写行之前读到的旧账
29 道门：27/29 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书", "执法登记"]}}
```

两红均非本批改动引入：

- **证书**：纯环境件（mathlib 未装配），与 L2／cov3／H3 报告同项；本批没碰 `lean/analysis/`。
- **执法登记**：门禁台账是「读旧账→再写本行」的时序自指——本批跑之前最新行是 L2 的 `55baf5fd`，所以读账时对不上 HEAD。跑完后直接 `py/enforcement_registry.py verify` 已绿（`problems: []`，登记行 262＝enforced 147／pure_law 80／broken 33），证明是时序不是缺陷。为守「只跑一次」纪律，未重跑 `gates.py`。

### 九-2 `taskbook close --base master`（只核验、不合并）

```
✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件
✓ 泄漏筛（report-only）——没有考题面可对
✗ 考题实跑绿——没有可跑的考题件名（test_*.py）
✗ gates 两趟对照——第二趟比基线多红：证书（基线来源：台账最近一行 commit=d57bb96b）
✓ 补笔检查——重渲 diff 空＋handbook --check 绿
✓ commit 信息含批号/规范前缀
✓ 预测面对账（本单无预测面，黄·不阻塞）
── 合计：3/7 项红（close 只核验，不合并）
```

三条红都是「本轨是法源／类型工单，不是 taskbook 派单」的结构性红，与 L2 报告同口径：①分支 diff 无 `runtime/tests/test_*.py` 考题件；②无可跑考题；③close 的 gates 对照读它自己的台账旧行 `d57bb96b`（基线红名单是「聊天口／执法登记」），与本 HEAD 的红名不同，`delta=-1` 仍被判「多红」。close 内部两趟 gates 的第二趟只剩「证书」一红（`first=["证书","执法登记"]`、`second=["证书"]`），也印证执法登记是台账时序、不是本批缺陷。补笔已做并提交（`AGENTS.md` 文件地图收入本报告，见 §十）。

---

## 十、提交（一本一提交＋签核／报告）

```
e5dca0a8 feat(type): N2-① context 收口——kind_of 取 id（content -> id），CTX-16 翻 typed
c6190680 feat(type): N2-② nameplate 收口——reg 预登记 set claim，NPL-06 翻 typed
5e5da47e chore(signoff): N2 收口证据包与 E1 代签入账（ph:594bf300c92e6b6e，用次 18/500）
1db4c0a4 docs: N2 context／nameplate 收口施工报告（两书翻 typed，13 本零漂）
415eacdd docs: N2 补笔——AGENTS 文件地图收入 REPORT-n2-ctx-npl.md（机械重渲）
<本报告修订提交>
```

改动文件共 9 件：`core/law/signature.toml`、`core/law/expr-gap.toml`、`core/law/rebases/ctx-npl-close.toml`、`core/law/signoffs.ndjson`、`generated/lean/context.lean`、`generated/lean/nameplate-registry.lean`、`generated/model/signoff-evidence-packets/ctx-npl-close.json`、`docs/HANDBOOK.md`（机械投影 `inputs_sha` 随动）、`AGENTS.md`（机械投影文件地图随动）。**agent-runtime 零改动**。

---

## 十一、下一步

1. N1 接 agent-runtime 剩余三条：AGT-15（铭牌字段语义）、AGT-19（取证来源）、AGT-21（`invoked` 设备位 `d` 的种类）。
2. 本支按令**不 merge**；收口走 `close --base master`。
