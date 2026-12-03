# N1 agent-runtime 收口施工报告（worktree：sihankor-wt-n1-agentrt／分支：law/agentrt-close／基底：master 2f14016d）

> 为什么开始：L2 完整泛型收口后，agent-runtime 仍整册 fallback，只剩 3 条公式定不了类型（AGT-15／AGT-19／AGT-21）。本批按主编排给的符号推导逐条复核、落签名或改公式，目标是把这本书翻成 `typed`，同时不动 context／nameplate 的两条欠账。
> 干了什么：复核三条推导并落 3 笔施工（另有 1 笔复核中发现的必需收紧），逐条跑语义档、推导、见证、签核；AGT-19 改公式身份，按 `core/law/rebases/` 申报 8 条身份波；最后重渲生成面、按「锚随法改」更新锚引文与 b88 前缀钉值。
> 结果如何：**agent-runtime 翻 `typed`**（typed 书 12→13），未定公式 5→2（只剩 CTX-16、NPL-06），降级 18→10（agent-runtime 0，context 10）；其余 14 本 Lean 生成物**逐字节不变**；推导 198 边红 0／判不了 0；见证 756/756；签核 151/151；`py/gates.py` 28/29 绿，唯一红＝基线既有「证书」（mathlib 未装配 `env_missing`，非证明失败）。

---

## 一、三条未定：符号推导复核（逐条）

### ① AGT-15 `declared_effect`／`declared_risk`／`plate_at`／`sess`——复核通过，四处签名落定

式子（一字未改）：
`sealed(e) ⟺ (declared(declared_effect(e)) ∧ declared(declared_risk(e)) ∧ (declared_effect(e), declared_risk(e)) = plate_at(epoch(sess(e)), subj(e)) ∧ plate_sha(e) = hash(canon_tuple((subj(e), declared_effect(e), declared_risk(e))))) ∧ …`

复核链（与工单一致）：
1. `canon_tuple : prod content (prod content content) -> content`；三元组 `(subj(e), declared_effect(e), declared_risk(e))` 落成 `prod content (prod content content)` → 三项都必须是 `content`。`subj : content -> content`，故 **`declared_effect`／`declared_risk : content -> content`**。
2. 于是 `(declared_effect(e), declared_risk(e)) : prod content content`；`plate_at` 第 2 实参 `subj(e) : content`，第 1 实参 `epoch(...) : content` → **`plate_at : content -> content -> prod content content`**。
3. `epoch : id -> content`（stable，AGT-16 用 `epoch(s)`），故 `sess(e) : id` → **`sess : content -> id`**（`sess` 是 proposed 行，可改）。
4. `declared` 已是六读泛型（`∀ α ∈ {count, content, set content, set claim, id, claim}. α`），含 `content`，`declared(declared_effect(e))` 自动通过。
5. 全仓 grep：`declared_effect`／`declared_risk`／`plate_at`／`sess(` 只出现在 AGT-15 一处，改签名无跨条波。字段是「内容值」不是集合，与题面 gloss「每次动手都要在账上自报当时那张铭牌怎么写的」一致。

**性质：补型（不是改公式、不是收紧对象域）**。签名改动不产生公式身份波（tide_poc 复核：申报面为空）。

### ② AGT-19 `ev(c, …)` → `ev(refs(c), …)`——复核通过，按工单口径落 `refs(c)`

原式：`completed(s) → ∃ c . c ∈ wo.accept(wo(s)) ∧ ev(c, deliverable(s)) = pass`
`wo.accept : id -> set claim` ⇒ `c : claim`；而 `ev : set evidence -> claim -> verdict` ⇒ 第 1 位要 `set evidence`。签名表里现成 `refs : claim -> set evidence`。改式：
`completed(s) → ∃ c . c ∈ wo.accept(wo(s)) ∧ ev(refs(c), deliverable(s)) = pass`

按工单要求**没有**选 `refs(gate(c))`：验收命令本身就是 claim，其证据直接由该命令的引用集取；多绕一道 gate 会把「命令的证据」换成「门的证据」，语义漂移。见证新增 C-AGT-19-d：命令自称判过、其引用证据判不过 → 不成立（旧读法会误判真）。

**性质：改公式（取证来源）**，公式身份变，必须申报（见 §三）。

### ③ AGT-21 `invoked` 收回 `id -> id`——复核通过，是收紧

`object_state(a) = agt.idle → ∀ d . ¬invoked(a, d)`；L2 把 `invoked` 放宽为 `∀ α ∈ {id, content}. id -> α` 后，`d` 无第二处约束，残余 `?4` 无人定种类。

全仓 `invoked(` 共 6 处（均在 agent-runtime 册），第 2 实参的约束：
| 公式 | 第 2 实参处约束 | 结论 |
|---|---|---|
| AGT-02 | `registered(d)`（`content` 谓词） | `d:id` 经 id→content coercion |
| AGT-03 | `rec_pair(e) = (a, d)`，`rec_pair : content -> prod id id` | `d:id` |
| AGT-10 | `effect(d)`（`id` 谓词）、`signed(s, d)`（`signed : id -> content`） | `d:id` |
| AGT-15 | `rec_pair(x) = (a, d)` | `d:id` |
| AGT-21 | 无其它约束（就是要定它） | `d:id` |
| AGT-31 | `must_review_cmd(d)`／`pending_sign(d)`（`content` 谓词） | `d:id` 经 id→content coercion |

**没有一处需要第 2 位是 `content` 作为主种类**；AGT-31 的两处是「引用取值当值用」，走既有单向 coercion（本册 coercion 10→13 次，全部是同向 id→content）。L2 B4a 报告本身即 0 清，除本书外无其它书用 `invoked`。故收回 `id -> id`：定义域变小、不引入任何新放行路径，假绿风险为负。

**性质：收紧（签名）**。

### ④（复核中发现的必需第 4 笔）`impls` 收回 `id -> set id`

三条落定后整册已 0 未定、0 降级，但 AGT-27 的 `impls(w)` 元素种类无约束，按 D6 被 skolem 成 `S_sk_1/2`，工具判 `typed_skolem`。SPEC-generic-types §F3 明写 **`typed_books` 与 `typed_skolem_books` 分两桶、不许合并**，而基线「typed 12」按 `typed_books` 计——只清到 typed_skolem 不算「翻 typed」。

复核 `impls` 全部调用点：只有 AGT-27（`count(impls(w))`，计数不约束元素）与 AGT-28（`v ∈ verifiers(w) → v ∉ impls(w)`，`verifiers : id -> set id` 钉住 `v:id`）；见证夹具也全用 id（`["w1","w2","w3"]`）。`∀ β ∈ {claim, id}` 的 claim 读法**无任何调用点**。收回 `id -> set id` 后 AGT-27 不再 skolem、AGT-28 判值不变，整册由 `typed_skolem` 落 `typed`。

**性质：收紧（签名）**，不改公式、不改见证判值。

---

## 二、逐条读数（每改一条即跑 `lean_sketch --all --semantic`）

| 步 | 提交 | 动作 | agent-runtime 语义 | 未定公式（全仓） | 降级（全仓） | 其它 14 本 |
|---|---|---|---|---|---|---|
| 基线 | `2f14016d` | — | fallback | 5 | 18 | 12 typed |
| ③ | `4425820c` | `invoked : id -> id` | fallback | 5→4（AGT-21 清） | 18→19 | 逐字节不变 |
| ① | `e833c71d` | AGT-15 四签名 | fallback | 4→3（AGT-15 清） | 19→18 | 逐字节不变 |
| ② | `2c2bd0f2` | AGT-19 改式 | **typed_skolem** | 3→2（AGT-19 清） | 18→10 | 逐字节不变 |
| ④ | `0e961523` | `impls : id -> set id` | **typed** | 2 | 10 | 逐字节不变 |

说明（诚实报账）：
- ③ 单独落时降级 8→9 是**混排升级判据的机械副作用**：AGT-03 原先靠「invoked 产物位泛型实例化」进混排，`d` 收窄成 id 后它不再用类型层新能力、回落到旧译法（它本身类型可判、不是新增未定）；②落定后整册全 typed，AGT-03 随全册出真类型，降级归零。未定数一路只减不增（5→4→3→2）。
- ② 之后是 `typed_skolem`（AGT-27 的 `S_sk_1/2`），④ 才清成 `typed`；两桶按 SPEC F3 不合并。

### 收口读数（真实输出摘要）

```
env PYTHONPATH=py python3 py/lean_sketch.py --all --semantic
  共 15 本：绿 15、红 0
  typed_books: 13（新增 agent-runtime）
  fallback_books: context, nameplate-registry
  degraded: 10（agent-runtime 0｜context 10）
  engine_disagreement: 0

agent-runtime：公式 43｜降级 0｜语义 typed｜334 行｜exit 0
    本册 coercion 13 次（id→content）；无桩、无过桥、无元组降级、无 skolem

env PYTHONPATH=py python3 py/derive_check.py
  edges 198｜red 0｜yellow_decided 198｜yellow_undetermined 0

env PYTHONPATH=py python3 py/witness.py
  夹具 727 条，756/756 项通过

env PYTHONPATH=py python3 py/signoff.py check
  151/151 项通过

env PYTHONPATH=py python3 py/symbols.py
  ok｜formula 262｜symbol 565｜rows 610｜arity_conflict 0｜expr-gap problems []
```

见证项数 755→756：AGT-19 三条夹具改为 `refs(c)` 取证并新增一条负例 C-AGT-19-d（“命令自称判过、引用证据判不过”），基座 755 项全部保留且全绿。

### 其余 14 本逐字节对表（对基线 `2f14016d` 的 `generated/lean/`）

```
SAME anchor-algebra    SAME blobstore       SAME context       SAME evidence
SAME evolution-control SAME intent           SAME layer-boundary SAME lease
SAME ledger            SAME memory           SAME nameplate-registry
SAME roundtrip-closure SAME session-convergence SAME tide-transaction
CHANGED agent-runtime
```

context／nameplate-registry 的模型书与签名一字未动（`git diff 2f14016d -- core/mathematical-model/context.toml core/mathematical-model/nameplate-registry.toml` 为空）。

---

## 三、身份申报（`core/law/rebases/n1-agt19-evidence-source.toml`）

只有 ② 改公式带来身份波，共 8 条；签名改动（①③④）不产生公式身份波（照 i2b 先例：符号表 type 改动不改公式身份）。

| fact_id | old | new | 原因 |
|---|---|---|---|
| AGT-19 | `si:bd5bd3c14f1893be` | `si:873fd73f06065465` | 取证来源 `ev(c,…)`→`ev(refs(c),…)` |
| AGT-29 | `si:fba0875f7056aeb3` | `si:2cb54690e1f78bae` | 上游 AGT-19 |
| AGT-30 | `si:0e7c9ad4738e8dd9` | `si:18d1847a1564a300` | 上游 AGT-19 |
| AGT-33 | `si:9976aa1146f23c56` | `si:2dc8760ff84e08b1` | 上游 AGT-19 |
| AGT-34 | `si:174f3a6626d073b3` | `si:b487f8b0697a5551` | 上游 AGT-33 |
| AGT-40 | `si:5d444aad72119128` | `si:793c5f96279e47d9` | 上游 AGT-34 |
| LSE-05 | `si:111e4bf2b98519b1` | `si:07f792548383ba17` | 跨册上游 AGT-19 |
| LSE-14 | `si:2c493d2d6f1dc37f` | `si:429ec690614adc3b` | 上游 LSE-05 |

`py/tide_poc.py`：58/58 项通过（漂移均有申报、无残留、身份表对回账本）。仓内无独立裁定文件，照 i2b 先例不挂空裁定指针。

### 随波重渲与「锚随法改」

- `generated/`：lean／identities／model-index／symbols／kernel-vectors／rust-identities／view／selftest 账与潮报全部工具重渲，未手写。
- `runtime/proofs/accept-gate-faithful.py`：锚 `accept-gate` 的 `quote` 随 AGT-19 新句更新（line 138 未位移），并注明 N1 起证据由 `refs(c)` 取集再判——这正是「法源改行、锚未随即红」传感器的预期动作。
- `runtime/tests/test_math_governance_b88.py`：agent-runtime 前缀 sha256 钉值按授权改写更新（`c4975e…`→`8daf3ae5…`），并在注释里写清「N1 授权重写 AGT-19，见 rebase 申报」；intent.toml 钉值未动。这是改**夹具**不改判据，照 P5-B／R2 先例。
- 核签/锚/内核三处复跑：`test_anchors_ext`＋`test_math_governance_b88` 24 项全绿；`kernel_check` 绿（262 条身份逐行一致、cargo test 绿、新鲜度绿）。

---

## 四、总门禁与收口

`py/gates.py`（提交后在干净树上跑；因共享门禁账与并行的 N2 会话存在写竞争，连跑以让台账最新行落回本 HEAD）：

```
29 道门：28/29 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书"]}}
```

唯一红＝「证书」：`CONV-01／CONV-07` 的 mathlib 未装配（`lean/analysis/.lake/packages/mathlib` 缺件，`env_missing`），**证明失败 0**——与 L1／L2／R2 报告同款基线红，非本批引入。

`py/taskbook.py close --base master`（只核验、不合并）：

```
收口闸 close：…/sihankor-wt-n1-agentrt（基线 master）
  ✓ 分支相对 master 有提交且 diff 含考题文件——8 笔提交；考题件：accept-gate-faithful.py、test_math_governance_b88.py
  ✓ 泄漏筛（report-only）——命中 11 处（不拦截，多为报告里的命令/路径字面量）
  ✓ 考题实跑绿——test_math_governance_b88:绿
  ✗ gates 两趟对照——第二趟比基线多红：证书（基线来源：台账最近一行 commit=d57bb96b；delta=0）
  ✓ 补笔检查——guide --agents 重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀
  ✓ 预测面对账（无预测面，黄·不阻塞）
── 合计：1/7 项红（close 只核验，不合并）
```

唯一红＝`gates 两趟对照`：比对基线取的是台账旧行 `d57bb96b`（其红名单为「聊天口／执法登记」），本 HEAD 两趟红名单都是「证书」，**delta=0**（没有新增红），只是旧基线的红项名字与现在不同名——R2 报告同款基线陈旧所致，不是本批引入。

---

## 五、性质汇总（哪条是收紧、哪条是改公式）

| 条目 | 性质 | 是否动公式 | 是否身份波 |
|---|---|---|---|
| ① AGT-15 四签名（declared_effect／declared_risk／plate_at／sess） | **补型**（铭牌字段＝内容值） | 否 | 否 |
| ② AGT-19 `ev(refs(c), …)` | **改公式**（取证来源） | 是 | 是（8 条） |
| ③ `invoked : id -> id` | **收紧**（设备位） | 否 | 否 |
| ④ `impls : id -> set id` | **收紧**（实现者集元素） | 否 | 否 |

效果归因：本批四条同批落地，书翻绿按纪律标 **confounded**；可单说的只有「④ 把 typed_skolem 落成 typed」和「② 清掉最后一条未定」两件，各自可回到单条提交的读数（§二表）。

---

## 六、边界与诚实报账

- 未动 context／nameplate 的模型书、签名与见证（那 2 条另有人管）。
- 未 merge；`close` 只核验。分支相对 master 5 笔施工＋收口提交。
- 本批无新增公式／新增签核包，故无需新建证据包与代签；签核门 `151/151` 绿。
- `expr-gap.toml`：AGT-15 三字段／`invoked`／`impls` 五条改记「已填／已清」并保留 readings 作史；AGT-21 residual 改 `kind=resolved`。工具固定黄行仍按「表达力缺口 12 条——缺泛型」报（工具文案未动，属范围外的展示陈旧，台账条目本身已逐条写明已清）。
- 见证 755→756 的 +1 是新增负例，不是回红。
- 门禁账是跨 worktree 共享 SQLite 流：与并行的 N2 会话有写竞争（最新行偶尔是对方 commit），本报告的门禁读数取「最新行＝本 HEAD」那一趟；`执法登记` 自门在同一趟内先读后写，故首跑可能报「台账过旧」，重跑即绿（仓内既有机制，R2 报告同款）。
