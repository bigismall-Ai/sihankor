# V1 lease＋evolution-control 定义层与公式级定理报告

- 工作树：`/Users/moc/workspaces/SiAgent/sihankor-wt-v1-lease-evo`
- 分支：`law/thm-lease-evolution`｜基底：`master`（`55ce17ef`）
- 日期：2026-12-04～05
- 一句话：**本批新增 2 条公式级定理（LSE-14、EVC-06），公式级总数 33→35；11 条 (b) 里 9 条保留 assumed，恰好一次没有被伪证。**

## 一、这事为什么开始

T1 侦察推荐先做 `lease`＋`evolution-control`：两书共用同一套“幂等键＋已结算重放／冲突＋未结算投递”符号，目标是把“恰好一次投递”建成定理。随后 X2 对 11 条 (b) 做反例预检，判定 **8 条假、2 条真、1 条定义式**，并实测两个消费者可同时执行两次、完成记录前有崩溃窗口。

本批因此调整为目标：**只证真的，假的原样登记，不把恰好一次缺失的前提写进定义。**

## 二、干了什么

1. 先读 X2 报告并做施工前预检：`REPORT-v1-lease-evo.preflight.md`。
2. 建公共类型层 `core/law/axioms/models/lease-evolution-common.lean`，`SId／SContent／SClaim／LeaseState` 只定义一次。
3. 建两书定义层：
   - `core/law/axioms/models/lease.lean`：LSE-14 成功取消事件模型；
   - `core/law/axioms/models/evolution-control.lean`：EVC-06 定时器效果账，以及 EVC-04 的字段绑定版回测模型。
4. 为支持“公共层只定义一次、各书只落本书符号”的零 import 核心档，`py/formula_link.py` 新增按序拼接的 `preludes`；原 `prelude` 保持兼容，并加空 `preludes` 负例。
5. 证成 LSE-14、EVC-06，各带链接件与证书，一条一提交。
6. EVC-04 复算与 X2 冲突：同 AST 渲染把 `post／frozen_expectation` 列为与 `v` 独立的自由参数，原式不是定义式而是假；另证字段绑定版并给机器反例，原式登记 assumed。
7. 两书整书进入一态覆盖：除 2 条 linked 外，其余 20 条全部逐条登记 assumed（含本批 9 条 (b)，以及非本批 11 条）。

## 三、公式级结果

| fact | 状态 | 定理／说明 | `#print axioms` |
|---|---|---|---|
| LSE-14 | **linked** | `F_LSE_14`：成功取消事件自带零提交、干净、已停与 cancelled 后态 | 空 |
| EVC-06 | **linked** | `F_EVC_06`：定时器效果账只投事件，不启 run；`start_run` 非恒假 | `[propext]` |
| EVC-04 | assumed（原式） | 字段绑定版 `EVC_04_definitional` 已证；原式自由变量反例 `EVC_04_generated_counterexample` 已证 | 两条均空；不计公式级 |

`formula_link --all`：**35/35 绿**；一态覆盖 **178/178（linked 35｜assumed 143｜第三态 0）**；负例自证过（正例 1＋坏料 3）。

## 四、9 条 (b) 为什么不是定理

| fact | 最小反例（X2） |
|---|---|
| LSE-02 | sealed 行可带 `base_commit="not-a-commit"`，`is_commit=false` |
| LSE-07 | `admitted(seq=1)` 后 `enqueued(seq=2)`：`pos=1≠seq=2` |
| LSE-08 | 同键异哈希冲突时实现判红而公式右件真；两消费者实测 `calls=2` |
| LSE-12 | `w1` 的产出可落共享根 `root≠scratch(w1)` |
| EVC-03 | 不可逆动作属四口但未获人批：实现 `admitted=false`，公式右件真 |
| EVC-04 | 固定 `v`，换两个不同预期使 `compare` 取不同判值；原式要求同一 `verdict_of v` 同时等于两者 |
| EVC-05 | 源指纹 `fp2`、冻结指纹 `fp1`、未人签：两种 baseline 取值各破一支 |
| EVC-07 | watchdog 可无新事实触发；`new_fact=true` 也可能不投；空窗仍可 `wake=1` |
| EVC-08 | 已结算仍 due；未到期也可 deliver；追发上限外仍时间性 due |

逐条理由与 revisit 已写入 `core/law/axioms/links/ASSUMED.toml`，指向 X2 报告对应节。

## 五、恰好一次为什么不成立

**当前没有“恰好一次投递”定理。** X2 的实测与代码路径都表明，现有实现只覆盖顺序 happy path 的重放去重，不覆盖并发与崩溃。要成为可证定理，至少同时具备：

1. **原子去重**：`(scope,key)` 有唯一约束，或 compare-and-set 只能有一个成功者；
2. **副作用与完成记录同事务**；若做不到，执行器必须对同一幂等键幂等；
3. **崩溃恢复**：in-flight 记录必须可判定归属并收口，不能崩溃后简单当作“无记录”重跑。

此外，同键同哈希重放、同键异哈希冲突且冲突不产生副作用、到期重派与普通投递共用同一原子键，也必须明确。**本批没有把这三件写进定义**，所以 LSE-08／EVC-08 保持 assumed。

## 六、EVC-04 与 X2 的冲突说明

X2 按意图读法把 EVC-04 判为 definitional；但 `formula_link` 复用 `lean_sketch` 同一棵 AST，实测渲染为：

```text
(v : SId) (post frozen_expectation : SContent)
verdict_of v = compare post frozen_expectation
```

`post／frozen_expectation` 是与 `v` 独立的全称参数。字段绑定版只能证明：

```text
verdict_of v = compare (post v) (frozen_expectation v)
```

原式则要求固定 `v` 对所有独立预期都成立，最小反例已由 `EVC_04_generated_counterexample` 机器核验。按施工令“复算冲突以复算为准”，原式登记 assumed。

## 七、验收实录

### 7.1 两条公式级定理

```text
$ python3 py/formula_link.py --check LSE-14
  [PASS] LSE-14：定理类型＝同一棵 AST 渲染（F_LSE_14）
  'F_LSE_14' does not depend on any axioms

$ python3 py/formula_link.py --check EVC-06
  [PASS] EVC-06：定理类型＝同一棵 AST 渲染（F_EVC_06）
  'F_EVC_06' depends on axioms: [propext]
```

### 7.2 EVC-04 定义式与反例（Lean 退出 0）

```text
'EVC_04_definitional' does not depend on any axioms
'EVC_04_generated_counterexample' does not depend on any axioms
EXIT=0
```

### 7.3 formula_link 负例

把 NPL-02 定理语句的 `∧` 改成 `∨`，闸当场红并点名：

```text
NPL-02：语句链接红——<stdin>:132:65: error: Type mismatch
F_NPL_02 i j has type
  dup i j ↔ sig i = sig j ∨ canon (spec i) = canon (spec j)
but is expected to have type
  dup i j ↔ sig i = sig j ∧ canon (spec i) = canon (spec j)
EXPECTED_REJECT=True
```

### 7.4 four_numbers

```text
形状：262/262 条公式（15/15 本书绿）
双向见证：262/262
推导边：198 条（红 0／已判定 198／判不了 0）
公式级有定理：35/262（本批 33→35）
模型级定理：4/262
语义降级 0｜fallback_books 0
```

### 7.5 lean_sketch

```text
共 15 本：绿 15、红 0
15/15 语义 typed｜每本降级 0｜fallback_books: []｜legacy_books: []
引擎/Lean 判定不一致 0 条
```

### 7.6 定义层探针

```text
$ python3 -m unittest discover -s experiments/rigs/theorem-line -p test_v1_lease_evo.py
Ran 3 tests in 0.540s
OK
```

探针核三件事：多前驱顺序与空数组负例、EVC-04 原式自由变量绑定、2 条 linked／9 条 (b) assumed 的一态登记。

### 7.7 gates 与 close

首次 `gates`（工作树有未提交报告／探针）实测 **31/33**：仅 `自报`（AGENTS 陈旧）与 `执法登记`（台账最新行不是 HEAD）红，其余 31 道全绿。已重渲 AGENTS，并把探针、报告、证书哈希修正一起提交。

`close --base master` 在干净 HEAD `b34c9842` 实测 **0/7 项红**：分支／考题、考题实跑、gates 两趟对照、补笔、commit 前缀、预测面对账全过；close 只核验、不合并。canonical 共享台账下两趟 gates 均只有 `执法登记` 红（最新行被并发会话写成别的 commit），Δ=0，落在政策差分带内。

按编排令改用隔离 `SIH_LEDGER_DB` 复跑两趟：第一趟 32/33（仅台账预热），第二趟 **33/33 全绿**：

```text
[PASS] 自检 … [PASS] 语句链接
33 道门：33/33 绿
{"tool": "gates", "status": "ok", "detail": {"failed": []}, "forms_pending": []}
```

隔离账本仅为避开多工作树抢写，跑完已删除；canonical `close` 证据保留在报告中。

## 八、提交与边界

- `921124f7` prep：定义层、反例预检、ASSUMED 并表、formula_link 多前驱支持；
- `118300d2` proof：LSE-14；
- `7183181e` proof：EVC-06（头注与证书哈希订正后 amend）；
- `b34c9842` docs：验收报告、定义层探针、AGENTS 重渲（`close` 实测 HEAD）。
- 未 merge、未 push、未使用 `--no-verify`。
- 证的是 Lean 模型，不是 `py/lease.py`／`py/evolution.py` 的运行时 refinement。
- 恰好一次仍未成立；本批没有用定义掩盖它。
