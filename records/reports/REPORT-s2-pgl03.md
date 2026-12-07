# S2 PGL-03 真证批报告：写入路径模型

日期：2026-12-04｜分支：`law/pgl03-writepath`｜租约：`ls-bfb7a85b7ad85b1b`｜基底：`master`

## 结论先行

PGL-03 已从 `assumed` 移出，进入公式级（`formula_link --all` 判 linked）。
**证的是**：「按写入路径构造出来的账本」页页有父、父都在册、无环——无环是**构造（追加闸）的后果**，不是外加的 `acyclic(Pg)` 前提。**不是**「任意页集合都无环」；任意父关系（如自环页）的反例仍然成立，见 `core/law/axioms/PGL-03.counterexample.lean`。

`#print axioms F_PGL_03` → `[propext]`（核心列表引理带来的标准公理；无新数学假设、无 `sorry`、无 `axiom` 引入无环）。

## 一、状态机模型（`core/law/axioms/models/ledger.lean`）

账本不是一个无约束的集合，而是一条**写入路径的产物**：

```lean
structure Entry where        -- 一次「追加一页」的登记项
  page : SId
  parents : List SId

structure Ledger where       -- 一个创世页 + 一串追加申请
  origin : SId
  steps : List Entry
```

- `seed L = [{page := L.origin, parents := []}]`：初始态，只有创世页且无父。
- `stepOK acc st`（追加闸）：新页号不曾在册 ∧ 父集非空 ∧ 每个父都已在册且
  **父的创建序号 `seqV` 严格小于新页序号**。
- `append acc st = if stepOK acc st then acc ++ [st] else acc`
  （不过闸的申请被拒，账本不变——append-only 写入路径的失败关闭语义）。
- `run L = L.steps.foldl append (seed L)`。

符号落地（全部住定义层）：

| 公式符号 | 定义 |
|---|---|
| `Pg` | `ids (run ledgerModel)`（创建顺序的页序列） |
| `parents p` | `parentsOf (run ledgerModel) p`（创建时登记的父集合；不在册取空） |
| `ancestor a b` | `Anc (run ledgerModel) a b`（父关系的传递闭包，严格祖先） |
| `genesis p` | `p = ledgerModel.origin`（创世页） |
| `count s` | `s.length`（页集合基数） |

`ledgerModel` 是 `opaque` 的一个 `Ledger`：Pg 是 0 元符号，指「那个账本」；
主定理对**任意** `Ledger` 成立，PGL-03 是它在 `ledgerModel` 上的实例。

## 二、主定理与不变式

`writepath_closed (L : Ledger)` 对任意写入路径账本证明三合取。携带的不变式
（`structure WF`，逐条由追加闸保下来）：

1. `Ranked`：每条登记父边的父页 `seqV` < 子页 `seqV`（闸直接给）；
2. `ParentsInScope`：任何登记父页都在册（闸的「父必须已存在」）；
3. `GenesisOnlyEmpty`：在册页父集为空 ⇒ 该页是创世页（闸要求新页父集非空）；
4. `originMem`：创世页始终在册（初始态有，且页号不曾在册挡住二次登记）；
5. `OriginEmpty`：创世页的父集为空（同上，登记项唯一且父集为 `[]`）。

证明结构：`WF_seed` → `WF_append`（逐条追加保不变式）→ `WF_foldl` 归纳到
`WF_run L`；`anc_rank` 沿 `Anc` 归纳得 `Anc E a b → a.seqV < b.seqV`；
`anc_not_self` 由 `Nat.lt_irrefl` 收口。

核对：全程零 import、零 mathlib、零 `axiom` 引入无环、零 `sorry`。
`propext` 来自 Lean 核心的列表引理（如 `List.find?_cons_of_pos`），不是本批
添加的假设；为把 `Quot.sound` 也挡在门外，证明里不用 `List.all_eq_true`／
`List.mem_map`／`List.find?_append`，改用自证的 `all_true_elim`／
`mem_ids_of_mem`／`lookup_append_left`。

## 三、三个合取各怎么证

1. **`count(parents p) = 0 ⟺ genesis p`**（`genesis` 独立定义为「页号 = 创世页」，不是定义式同义反复）
   - →：`p ∈ Pg` 给出它的登记项 `e`（`lookup`）；若 `e.parents = []`，
     `GenesisOnlyEmpty` 逼出 `e.page = L.origin`，即 `genesis p`。
   - ←：`p = L.origin` 时，`OriginEmpty` 给出该登记项父集为空，故 `count = 0`。
2. **`parents(p) ⊆ Pg`**：`ParentsInScope` 对 `e` 展开，逐父给「在册」；
   在册集合只增不减（追加只往尾部加）。
3. **`¬ancestor(p,p)`（主定理）**：`ancestor` 是父边传递闭包。`Ranked` 使每条
   父边 `seqV` 严格递增，`anc_rank` 沿闭包归纳得祖先的 `seqV` 严格小于后代；
   取 `p` 为后代得 `p.seqV < p.seqV`，与 `Nat.lt_irrefl` 矛盾。

## 四、诚实边界：这条到底证明了什么、没证明什么

**证明了**：只要账本是从创世页起、经上述「追加闸」一页页长出来的，它的每个
在册页就满足 PGL-03 的三合取。无环性不需要作为前提写进公式——追加路径根本
不给环留入口（父必须先于子），这是构造的后果。

**没证明**：
- 不是「任意页集合都无环」。给定任意父关系函数（如 `parents 0 = [0]`），
  `ancestor(0,0)` 仍成立；`PGL-03.counterexample.lean` 的反例继续有效，
  它正好圈出本定理的边界。
- 不是运行时 `py/page_ledger` 实现的 refinement 证明：本模型把「追加闸」
  抽象成 `stepOK`，没有证 Python 实现与 `stepOK` 逐行一致；也没有把
  「同号异字节即抛」等执法面错误路径纳入取值面。
- 不是「Pg 可以是任意集合」：Pg 是 0 元符号，本模型把它落在
  `opaque ledgerModel` 上；结论是**模型内**成立。它的价值在于把「无环」
  从假设变成构造的后果，而不是给出集合论层面的普遍命题。

## 五、验收输出（本批实跑）

- `lean core/law/axioms/models/ledger.lean` → 退出 0，约 0.33s。
- `formula_link --render PGL-03`：
  绑定（无）；类型
  `(∀ p : SId, ((p ∈ Pg) → (And (And (Iff (Eq (count (parents p)) 0) (genesis p)) (∀ sub1 : SId, (sub1 ∈ (parents p) → sub1 ∈ Pg))) (Not (ancestor p p)))))`
- `formula_link --check PGL-03` → PASS；`#print axioms F_PGL_03` → `[propext]`。
- `formula_link --all` → 17/17 绿｜负例自证过；一态覆盖 37/37
  （linked 17｜assumed 20｜第三态 0）。
- `four-numbers` → 公式级有定理 **17/262**（本批 16 → 17，只加 PGL-03）；
  15/15 本书 typed、语义降级 0。
- `lean-sketch --all --semantic` → 15 本绿、降级 0、引擎/Lean 不一致 0。
- `gates` → 33 道门在干净 HEAD 上全绿（含证书门 29/29）。
