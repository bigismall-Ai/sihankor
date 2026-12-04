# Z1 上下文闭集落地报告

## 结论

- **CTX-23 已绑真实源**：公式里的 `W` 改为 0 元常量 `dropped_why_closed`，唯一来源是 `core/law/context-kinds.toml [dropped_why].closed`；常量换值负例真实跑红。
- **CTX-28 已真执法**：公式里的 `slots` 改为 0 元常量 `context_slots_closed`；装配入口对每个最终入选节检查 `declared_slot=true`、槽位在闭集内、槽位等于种类序。未知／未声明／错位均整单拒装并点名。
- **候选位置清单**：`0..20`（21 个），依据是现有装配器的 0 基种类序；同类多节共享种类序槽位，槽内按 id 排序。
- **待用户签：1 处**——上述“0..20 种类序槽位”口径与 `core/law/context-slots.toml` 政策件本身。政策件未代签。

## 前因与范围

用户 2026-12-04 批准本轨：CTX-23 绑真实数据源，CTX-28 不仅标 `pure_law`，还要真实现。三路审查（`R1-semantics.md`／`R2-implementation.md`／`R3-formal.md`）一致发现：

1. `W` 在生产实现里已固定为 `context-kinds.toml [dropped_why].closed`，但公式仍把它当自由参数，任意集合可洗白越界 why。
2. `slots` 没有生产实现；`skeleton.slots` 是任务书骨架节，`concurrency-policy [slots]` 是锁槽位，`render_policy` 是渲染去向，都不是 `slot_of : content -> count` 的位置编号。
3. 当前装配器唯一真实的位置维来源是 `load_registry` 的 `enumerate(kinds)` 与 `cards.sort((order, id))`。

本轨只做上下文闭集常量与执法，不改渲染去向、不改任务书骨架、不 merge。

## 两笔提交

1. `66400b92 fix(ctx23): 逐出原因闭集绑定真实常量`
2. `feat(ctx28): 槽位闭集常量与装配执法`（本报告随该笔提交）

### CTX-23 改动

- `context.toml`：CTX-23／CTX-23-full 的 `W` → `dropped_why_closed`。
- `signature.toml`：登记 `dropped_why_closed` 为 0 元 `meta` 常量，note 指向真实数据件。
- `CTX-23.link.toml`：formula／statement／symbol_map 同步。
- Lean 定义层与定理：`W` → `dropped_why_closed`，保留“源表成员 → 公式常量成员”的桥。
- 见证与整册模型：不再给自由参数 `W` 赋值，改用真实六值闭集。
- `core/law/rebases/ctx23-closed-constant.toml`：申报 CTX-23／CTX-23-full 及全部 9 个下游身份变化。
- `py/formula_link.py`：新增 0 元常量换值负例；把 `dropped_why_closed` 改成 `["bad"]` 必须红。

### CTX-28 改动

- 新数据件 `core/law/context-slots.toml`：`closed=[0..20]`，逐条声明 `number/kind/meaning/source`；版本指纹由装载器按全文哈希派生为 `cs:<16hex>`。
- `py/context_assembler.py`：
  - 新键 `slot`／`declared_slot` 进入装配单键闭集；
  - `load_context_slots()` 失败关闭，缺段／越型／缺行／编号不齐即拒载；
  - 生产注册表装载时逐条核对政策件种类序与 `context-kinds.toml` 一致；
  - `_check_selected_slots()` 只约束最终入选节，坏节逐点点名后整单拒装；
  - 结果与账本保留 `slot`／`declared_slot`／`slots_version`。
- `runtime/sihruntime/context.py`：生产装配单在封存前显式声明槽位，再过同一装配器闸；账本每节带槽位读数。
- `context.toml`／`signature.toml`／`CTX-28.link.toml`：公式常量、0 元符号、符号桥同步。
- Lean：`contextSlotOrders` 源表＋`context_slots_closed` 常量＋成员桥；`F_CTX_28` 仍证“入选登记闸的后果”，边界明写不是运行时 refinement。
- `enforcement-registry.toml`：CTX-28 `pure_law` → `enforced`，机核钉指向 `py/context_assembler.py::CTX-28 ...`。
- `model-coverage.toml`：给新执法点补 CTX-28 法条通行证。
- 见证／整册模型／运行时考题／接门桶计数同步。

## 候选槽位清单与依据

| 槽位 | 种类 | 含义 |
|---:|---|---|
| 0 | charter | 代理章程／身份 |
| 1 | task | 用户任务正文 |
| 2 | intent | 意图坐标 |
| 3 | tool-def | 工具定义 |
| 4 | tool-result | 工具结果 |
| 5 | skill | 技能 |
| 6 | project-rule | 项目规则 |
| 7 | repo-map | 仓库地图 |
| 8 | locator | 定位卡 |
| 9 | snippet | 代码／文档片段 |
| 10 | history | 历史摘要 |
| 11 | memory | 记忆命中 |
| 12 | handoff-shared | 父代理显式共享 |
| 13 | progress-doc | 进度文档摘要 |
| 14 | session-legacy | 上轮会话遗产 |
| 15 | progress-mirror | 进步镜 |
| 16 | intent-history | 意图历史投射 |
| 17 | intent-tree | 任务树 |
| 18 | cold-summary | 冷面摘要 |
| 19 | route-pointer | 冷面路标指针 |
| 20 | verify-result | 验收结果 |

依据：`py/context_assembler.py::load_registry` 按 `context-kinds.toml` 的 `[[kind]]` 顺序建 0 基 `order`，`assemble` 按 `(order, id)` 固定排序。政策件只是把这条真实顺序显式化，没有凭空引入新编号。

**待签边界**：仓内没有“每小节唯一序号”的独立法源，也没有最大节数声明。因此本批采用最小候选——种类序槽位；若用户改裁为每小节唯一序号，须同时给最大节数／编号来源，再修订政策件与执法面。

## 验收真输出

### CTX-23 常量换值负例

命令：`python3 experiments/rigs/z1-ctxslots/probe_ctx23.py`

```json
{
  "fact_id": "CTX-23",
  "constant": "dropped_why_closed",
  "mutated_to": ["bad"],
  "ok": false,
  "detail": "CTX-23：语句链接红——<stdin>:203:28: error: Tactic `unfold` failed to unfold `dropWhys` in",
  "lean_error": "<stdin>:203:28: error: Tactic `unfold` failed to unfold `dropWhys` in"
}
```

### CTX-28 合法／非法位置真跑

命令：`python3 experiments/rigs/z1-ctxslots/probe_ctx28.py`

```text
closed = [0,1,2,...,20]
slots_version = cs:98e6ca4ca420531f
legal      = ok=true ｜charter slot=0 declared=true｜snippet slot=9 declared=true
unknown    = ok=false｜CTX-28 拒装：a.py#1-2 的槽位 21 不在 context_slots_closed ...
undeclared = ok=false｜CTX-28 拒装：a.py#1-2 未声明槽位（declared_slot=false）
mismatch   = ok=false｜CTX-28 拒装：charter:probe 的槽位 1 与种类序 0 不一致
```

装配器自检：`121/121` 项通过，含槽位政策全文指纹、closed／slot.number 不一致拒载、CTX-28 四臂。

### Lean／公式链接／四数

```text
lean_sketch --all --semantic：
  共 15 本：绿 15、红 0｜降级 0｜fallback_books=[]
  context｜公式 29｜降级 0｜语义 typed

formula_link --all：
  一态覆盖：156/156（linked 33｜assumed 123｜第三态 0）
  语句链接：33/33 绿｜负例自证过（正例 1＋坏料 4）

four_numbers：
  形状 262/262（15/15 本书绿）
  双向见证 262/262
  推导边 198｜红 0｜判不了 0
  公式级有定理 33/262
  语义降级 0
```

### 门禁与收口

- 首轮全量门发现并修复：Rust 身份表未重渲、模型覆盖新执法点未登记、接门机核钉格式、接门桶计数、`AGENTS.md` 新鲜度。
- `kernel_check.py`：`262 条身份逐行一致=True｜cargo test 全绿=True｜新鲜度=True`。
- 隔离台账全量门：`31/33`；剩余 `自报`／`执法登记` 已分别用 `guide --agents`＋`guide --check`、隔离 `SIH_LEDGER_DB` 的 `enforcement_registry.py verify` 定向复绿。
- 资源协调令期间未重复启动全量门；`taskbook close --base master` 待 S3 收口通知后执行。

## 签核

- CTX-23：证据包 `ph:73d83ca8fc152f79`，七件全过，`delegated_signed`，授权 `m:b52f906d5e9018e0`，用次 **23/500**。
- CTX-28：证据包 `ph:53ac40d0a2cf54aa`，七件全过，`delegated_signed`，用次 **24/500**。
- `context-slots.toml` 政策件本身未代签；公式／符号／词册等内容部分已按 E1 代签。
- 全册 `sorry` 命中 0。

## 已知边界

- CTX-28 的 Lean 定理证的是定义层“入选登记闸”的构造后果，不是 Python 运行时逐行 refinement。
- 新装配单的 `ctx_version` 会因显式槽位字段换版；旧装配单若缺 `slot`／`declared_slot`，重放会被新闸拒装。本批未做旧账迁移。
- 候选槽位口径与政策件待用户签；在签字前，它可按已批准的候选值运行，但不得宣称为人签政策。
