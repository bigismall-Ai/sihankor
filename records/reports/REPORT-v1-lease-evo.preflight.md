# V1 lease＋evolution-control：反例预检（施工前冻结）

- 分支：`law/thm-lease-evolution`｜基底：`master`（`55ce17ef`）
- 外部预检：`/Users/moc/workspaces/SiAgent/experiments/rigs/theorem-line/X2-precheck.md`
- 范围：从两本模型书现数 11 条 (b)：lease 5 条，evolution-control 6 条。

## 一、逐条预检结论

| fact | 预检 | 最小反例／依据 | 本批处置 |
|---|---|---|---|
| LSE-02 | false | sealed 行可带 `base_commit="not-a-commit"`；`is_commit` 为假。X2 §3.1 实测。 | assumed，不证 |
| LSE-07 | false | `admitted(seq=1)` 后 `enqueued(seq=2)`：待服务位次 `pos=1`，账行号 `seq=2`。X2 §3.2／T2 §2.4。 | assumed，不证 |
| LSE-08 | false | 同键异哈希冲突时实现判红，公式右件仍真；两消费者可同时执行两次。X2 §2.2／§3.3。 | assumed，不证 |
| LSE-12 | false | `w1` 的产出可落共享根 `root`，而 `scratch(w1)=s1`；仓内无写入口执法。X2 §3.4。 | assumed，不证 |
| LSE-14 | true | 取消转移只在零提交、干净、已停时允许；8 个安全态仅 `(0,T,T)` 可达取消。X2 §3.5。 | 建模型并证 |
| EVC-03 | false | 不可逆动作属四口但未获人批：实现 `admitted=false`，公式右件真。X2 §3.6。 | assumed，不证 |
| EVC-04 | **本批复算与 X2 冲突** | X2 按“意图读法”判 definitional；但 `formula_link` 同 AST 渲染为 `(v : SId) (post frozen_expectation : SContent)`，即 `post`／`frozen_expectation` 是独立全称参数。固定 `v`，换一个预期即可让 `compare` 变值，`verdict_of v` 不可能同时等于两者。 | 原式 assumed；另证“字段绑定版”定义式，不计公式级 |
| EVC-05 | false | 源指纹 `fp2`、冻结指纹 `fp1`、未人签：`baseline=fp2` 则第二支假，`baseline=fp1` 则第一支假。X2 §3.8。 | assumed，不证 |
| EVC-06 | true | 定时器可达效果只有投事件，不直接启 run；8 个原始真值态中 5 个可达且全真。X2 §3.9。 | 建模型并证 |
| EVC-07 | false | watchdog 可无新事实而触发；`new_fact=true` 也可能不投递；空窗仍可 `wake=1`。X2 §3.10。 | assumed，不证 |
| EVC-08 | false | 已结算闹钟仍 `due=true`；未到期请求也可 `deliver=true`；追发上限外闹钟仍时间性 due。X2 §3.11。 | assumed，不证 |

## 二、EVC-04 冲突的机械复算

`python3 py/formula_link.py` 复用 `lean_sketch` 的同一棵 AST，实测渲染：

```text
binders = (v : SId) (post frozen_expectation : SContent)
prop    = verdict_of v = compare post frozen_expectation
```

因此“把 `verdict_of` 定义成 `compare`”只能证明字段绑定后的意图式：

```text
verdict_of(v) = compare(post(v), frozen_expectation(v))
```

不能证明原式：原式把 `post`／`frozen_expectation` 量化成与 `v` 无关的自由参数。最小反例为同一 `v`、两个不同预期，使 `compare` 取不同判值。按施工令“复算冲突以复算为准”，EVC-04 原式登记 assumed；定义式证明只作意图说明，不挂公式级链接件。

## 三、恰好一次预检

当前没有“恰好一次”定理。X2 实测两消费者 `calls=2`，且 `execute()` 与完成记录之间存在崩溃窗口。原子去重、副作用与完成记录同事务（或执行器幂等）、崩溃恢复三件缺一不可；本批**不把这三件写进定义**，因此 LSE-08／EVC-08 保持 assumed。

## 四、开工纪律

- 8 条 X2 false 加 EVC-04 复算冲突，共 9 条 assumed；只证 LSE-14／EVC-06。
- 不 `sorry`、不 `axiom` 冒充、不定义凑公式、不 merge。
- 每条证明前本预检已在位；证成一条单独提交。
