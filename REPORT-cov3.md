# 类型覆盖率分片 3 施工报告（worktree：sihankor-wt-cov3／分支：law/types-cov3／基底：master）

## 一、结论先行（给不看细节的人）

1. **73 个符号里填了 71 个的类型，2 个判不出留 `proposed`**（`declared_effect`、`nudged`，理由见 §三）。
2. **降级数 39 → 39**（没升也没降）。不是白干：四本重债书各自还缺别的分片负责的符号，
   单填这一片凑不齐「整本全有类型」，所以整本仍按规矩退旧译法。**已定类型符号 331 → 402（+71）**。
3. **三道点名关全绿**：`lean_sketch --all --semantic` 14 本绿、`symbols` 绿且 `arity_conflict` 0、
   `derive_check` 195 条边红 0／判不了 0。
4. **词册补 4 条**（前决／共存／疑似／孤儿），**17 个符号提 `stable`**（type＋term 齐）。
5. `py/gates.py` 26/28 绿；两红都不是本片改出来的（§五逐条说清）。
6. 签核：E1 证据包七件全过，**包哈希 `ph:bcc3e4a50f164dfe`**，代签
   `m:b52f906d5e9018e0`／actor `d`（用次 7/500）。

---

## 二、改了什么（只动两件法源数据件）

- `core/law/signature.toml`：本片 71 个符号填 `type`；17 个补 `term` 并提 `status = "stable"`。
  **清单外的符号一个没碰**（改动名逐条在 §六）。
- `core/law/terms.toml`：新增 4 条（全带公开谱系锚点）：
  `precondition`（前决，STRIPS／PDDL 前置条件）、`coexist`（共存，多版本共存）、
  `suspect`（疑似，实体解析候选重复对）、`orphan`（孤儿，图论不可达结点）。
- 生成面随工具重渲：`generated/lean/` 四本 fallback 书只变一行「为什么退」的说明
  （本片让这些书第一次「有已定类型符号」，说明从「无已定类型符号」改成「有 N 条定不了」）；
  `AGENTS.md` 补上基底漏渲的 `REPORT-s3-splitmid.md`（基底即陈旧，非本片引入）；
  E1 证据包 `generated/model/signoff-evidence-packets/cov3-types.json` 与核签账入账。

## 三、判不出的两个（留 `proposed`，不硬套）

| 符号 | 为什么判不出（同一式子两种种类，二选一必把另一头判死） |
|---|---|
| `declared_effect` | AGT-15 里既进 `declared(…)`（`declared : set content → Prop`，要求**集合**），又进 `canon_tuple((subj, declared_effect(e), …))`（`canon_tuple : prod content (prod content content) → content`，要求**单值 content**）。两条既有类型都是铁板，这个符号只能是其中之一。 |
| `nudged` | AGT-24 是 `nudged(t)`，`t` 是轮次窗（`time`）；AGT-37 是 `nudged(w)`，`w` 是工作位（`same_result_count(w)`／`close_after(w)` 的宿主，取值当 `id`）。一名两义。 |

> 这两条与 T5 报告里 `ebb.record`／`derived`／`recompute` 同族：**模型书一词多义**。
> 要消掉只能改模型书（拆名）或扩类型语言（命题作实参），都超出「只改签名表与词册」的授权。
> 真值为空时符号门不判对错（`proposed` 允许空），所以留空比硬填安全。

## 四、判读口径与跨片耦合假设（给总编排对表用）

本片类型不是凭空写的，逐条依「式子里的位置＋已定类型邻居」推：

- **对象域**：`object_state : content → state`（既有类型，注里明写「代理／租约／潮汐结果」）
  逼出代理、成员、会话、批次、设备条、小节、材料一律 `content`；
  判 `id` 的是登记项、决策、意图、设备/组件、计划、命令之外的「被指认者」（`sig : id → …`、
  `pure : id`、`deliverable : id → claim` 等既有类型作锚）。
- **账本前后态** `L0／L1` 取 `content`：THM-03 写 `hash(L1) = hash(L0)`，而 `hash : content → content`
  是既有铁板——取 `set content` 会让这条式子永远判不了。
- **`evidence_req／missing`** 取 `set (set claim)`：CTX-20 要 `q ∈ evidence_req(a)` 且
  `resolvable(q)`，而 `resolvable : set claim → Prop` 是既有类型，所以元素必须是 `set claim`。
  同一推理使 `arg(e)` 返回 `prod content (set (set claim))`。
- **需要跨片同口径的几处（本片先落，若兄弟片取了另一头，由总编排按降级数裁）**：
  `kind_of` 取 `id`（故 `unit_budget : id → count`）；`call` 取 `content`（故
  `result_in_turn : time → content → Prop`）；`repair` 取 `content`（故 `traced : content → Prop`）；
  `span` 取 `content`（故 `logged_span : content→content→content → Prop`）；
  `catalog` 取 `content`（故 `catalog_read : content → Prop`）。
- **`plate_of`**：取 `id → prod (prod content content) (prod content content)`（口号＋规格＋出处，
  依既有 `sig : id → …`）。注意铭牌册 NPL-01／NPL-04 **本来就判不了**，病根不是本片：
  同一条 `i` 既被 `sig : id → …` 要求 `id`、又被 `spec : claim → content` 要求 `claim`——
  这是既有类型之间的一词两义（§五-3 附读数原文）。

## 五、验收（贴真实机器输出）

### 1. Lean 语义档

```
  [SELFTEST] 通过：坏式三条被杀、好式（∈／⊆／Σ／∪／有界量词）Lean 真接受
  [PASS] agent-runtime｜公式 43｜降级 16｜语义 fallback
  [PASS] context｜公式 29｜降级 15｜语义 fallback
  [PASS] nameplate-registry｜公式 18｜降级 1｜语义 fallback
  [PASS] tide-transaction｜公式 38｜降级 7｜语义 fallback
  共 14 本：绿 14、红 0
  "degraded": 39, "typed_symbols": 402, "sorts": 18
```

（改前同一条命令：`"degraded": 39, "typed_symbols": 331`。目标是「不上升」，达标。）

### 2. 符号门

```
{"tool": "symbols", "status": "ok", ... "arity_conflict": 0, "problems": [], "rows": 583, "double_read": 0}
```

### 3. 推导边

```
{"tool": "derive-check", "status": "ok", "detail": {"edges": 195, "red": 0, "undetermined": []}}
```

### 4. 总门禁（`python3 py/gates.py`，26/28 绿）

```
  [FAIL] 证书      ← 环境缺件：mathlib 包未装配（lean/analysis/.lake/packages/mathlib 不在；未验，非证明失败）——CONV-07／CONV-01
  [FAIL] 执法登记  ← 门禁台账过旧：最新行 commit ≠ HEAD（门禁账库共享 ~/.sih/sihankor/ledger.sqlite，最新行来自兄弟工作树）；另「候选面被手改」为基底旧账（code refs 行号漂移，与本片无关）
  28 道门：26/28 绿
```

两红都**不是本片改出来的**：证书门要 mathlib 环境（盘上没有，且它自己标「未验，非证明失败」）；
执法登记门读的是四片共用的账库，谁最后跑谁写行，并行四片时天然对不上 HEAD。
`自报` 门（AGENTS.md 新鲜度）在基底是红的，本片随重渲顺手转绿。

## 六、提交（5 笔，按书分批）

```
3444266 feat(law): 分片3 词册补 4 条＋17 符号提 stable；生成面重渲与 E1 代签入账（降级 39→39）
d77864c feat(law): 分片3 类型化（4/4）运行时册 23 条——成员/会话/批次走 content，决策走 id；declared_effect／nudged 判不出留空
0e57579 feat(law): 分片3 类型化（3/4）上下文册 24 条——代理/小节/材料走 content，轮次走 time
ff8b635 feat(law): 分片3 类型化（2/4）铭牌册 7 条——登记项走 id，判值三档走 verdict
d7cf22c feat(law): 分片3 类型化（1/4）潮汐册 15 条——闭包/环/对账走 set id，账本前后态走 content
```

## 七、73 条清单的逐条类型（机器可对）

```
Affect            id -> set id                      | G                set id
L0                content                           | L1               content
advanced          content -> time                    | agt.removed      state
arg               content -> prod content (set (set claim))
assemble          set content -> set content        | audit.process    id
budget            content -> count                  | cancelled        content
canonical         set content -> content            | catalog_read     content
closed.value      bool                              | coexist          id -> id
completed         content                           | cycle            set id
decided_by        id -> id -> verdict               | decision.subsumes id -> id
declared_effect   （判不出，留空）                    | declared_unknown content
devices           id -> set id                      | divisible        count -> count
dropped           content -> time                   | evidence_req     content -> set (set claim)
gate_bound        id                                | handoff          content -> content -> time
hash_ok           id                                | inline           content -> content
inlined           content                           | lock             content -> content
logged_span       content -> content -> content     | moved            content -> state -> state
must_review_cmd   content                           | nudge_after      id -> count
nudged            （判不出，留空）                    | original         content -> content
orphan            id                                | paired           id
payload_hash      content -> time -> content        | plan_cyclic      id
plate_of          id -> prod (prod content content) (prod content content)
precondition      id -> set id                      | push_tool        content
query             set claim -> time                 | rec_pair         content -> prod content content
recompute_trace   id -> content                     | rejected         content -> content
result_in_turn    time -> content                   | reverse          content -> set id
same_precondition id -> id                          | sections         content -> time -> set content
serves            content -> id                     | sess             content -> content
signed            id -> content                     | signed_tree      content -> content
signoff.signed    content                           | stale            set content
start             content                           | stricter_of      verdict -> verdict -> verdict
summarized        content                           | suspect          id -> id
text              content -> content                | tide.process     id
total             content -> count                  | traced           content
unit_budget       id -> count                       | verifier         evidence -> id
volatile          content                           | wo.batches       content -> set content
wo.failed         content                           | wo.sealed_hash   content -> content
wo.snap           set claim -> content
```

## 八、签核与收口

```
py/signoff.py sign ph:bcc3e4a50f164dfe --delegate m:b52f906d5e9018e0 --actor d \
  --reason "分片3 补类型：降级 39→39（71 条填 type，2 条判不出留 proposed）"
→ delegated_signed｜代签者 d｜授权 m:b52f906d5e9018e0（principal moc）｜用次 7/500
→ 证据包七件：witness_bidirectional／derive_counterexample／lean_semantic（降级 39）／
  identity_wave／semantic_diff／expected_false／tide_closure（无删除，不要求）全过
```

按令**不 merge**，分支留 `law/types-cov3`，收口请用 `--base master`。
