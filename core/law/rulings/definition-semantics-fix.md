# 定义批语义修复（生成元／可逆／收域／去自反／断环）

本件是裁定叙事的冷档；法源件只留裁定指针。本件已签发。

## 一、判定

- 上一批新增的定义公式有九处语义错：要么把定义写成了全论域二分、要么右侧丢了变量、要么自反闭包恒真、要么纯改名。
- 修法优先级：能改定义就改定义（改文本＝改身份，逐条申报）；定义必然要发明运行面语义的，退回本原（role=primitive），公式从模型书删。
- 只动本批新增的定义与其直接上游，不动既有 44 条其他条文。

## 二、改定义（七条）

- ONT-13：`Rep(i) ⟺ i ∈ I ∧ (convert(i) ∨ project(i) ∨ normalize(i))`——回到 layer-split 的生成元口径。
- ONT-18：convert 加可逆条件 `∃ j . after(j, i) = id`，与 ONT-06 同气相求。
- ONT-19：project 加幂等条件 `after(i, i) = i`，与 ONT-07 同气相求；与 convert 不再二分全论域。
- ONT-20：论输出口 `Out(i)`（不是跑出值 `out(i)`），并带幂等。
- TID-10：`paired(x)` 的量化域收到 x 的波及闭包（`p ∈ closure(G, x)`），不再右侧无 x 成全局常数。
- AUD-06：`readonly(x)` 按 x 的写入面切片比账本——`hash(slice(L0, x)) = hash(slice(L1, x))`；`⌉` 不在式子词法里，`slice` 为可解析具名写法（本原，不另裁切片语义）。
- GRA-06：`cycle(G)` 去自反闭包，改「出边＋回得来」：`∃ x . ∃ y . edge(x, y) ∧ y ∈ closure(G, x)`；`edge` 按谓词记（关系与其 0/1 特征函数两读同义）。

## 三、断定义环（一条）

- TID-12 上游由 TID-06 改挂 TID-01／TID-02：TID-05 用 pass_all、TID-12 又挂 TID-06，TID-06 挂 TID-05，定义面成环；改挂后 pass_all 只依赖波及面与哈希门控。

## 四、退回本原（两条，公式删除）

- GRA-11：`derived(d, x) ⟺ derived_from(d, x)` 是纯改名且占用 THM-03 的 derived 词根，撤回公式；`derived` 记本原，现只用于 THM-03 的 `derived(gloss, version)`，正名待裁。
- TID-13：`handwritten(x) ⟺ ¬parseable(x)` 把「人工命名」偷换成「不可解析」，撤回公式；`handwritten` 记本原，TID-08 照旧按符号约定使用。
- 两条对应的材料断言 M-009／M-036 转 pending，不悬空；见证夹具同步撤下。

## 五、波及

- 身份变十一条：ONT-13／18／19／20、TID-10／12、AUD-06／08、GRA-06／07／08；逐条申报见 `core/law/rebases/definition-semantics-fix.toml`。
- AUD-08、GRA-07、GRA-08 文本未动，仅因上游身份变；删两条（GRA-11、TID-13），模型书 81 → 79 条。
- 符号表增 `slice` 一条本原；`derived`／`handwritten` 的 role 由 defined 改 primitive。

## 六、边界

- ONT-13 的「当且仅当」只覆盖生成元；生成元拼生成元仍是表示件（AX-REP 闭包）不由此式推出，闭包仍由 AX-REP 单独承担。
- slice 的切片语义（按写入面切账本）待运行面裁定，本批只保证式子可解析、指向 x。
- 覆盖门不因删公式误红：材料与见证两条线同时撤下，不留悬空指针。

来源：2026-10-22 用户裁定（定义批语义问题清单）。
