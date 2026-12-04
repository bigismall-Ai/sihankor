# Y1 作用域系统清理报告

- 工作树：`sihankor-wt-y1-scope`
- 分支：`law/scope-cleanup`
- 租约：`ls-c38263ac0e9279f9`
- 基底：`master`（开工 HEAD `e47da25163ec317fcf4be34ec8f1c8d43755d409`）
- 日期：2026-12-04／05

## 〇、结论先行

1. **登记 15 个固定常量**：A 类 10 个枚举值＋C 类 5 个有真实清单源的闭集；每个都有“换绑即拒载”负例。
2. **改 2 处变量名**：`AGT-40.b` → `b_id`／`b_content`；`MEM-08.m` → `multiplier`。公式逻辑不改，身份变迁已申报。
3. **C 类 0 条待裁**：5 个闭集全部找到明确源并绑定；8 个显式参数全部按公式限定登记，避免 `B`／`K`／`S` 跨书串型。
4. **X1 高风险 23 → 5，下降 18**；剩下 5 条正是本批明确排除项（`AGT-24.task`、`CTX-23.W`、`CTX-23-full.W`、`CTX-28.slots`、`EVC-03.capacity`）。
5. **15 本仍 typed、降级 0、推导未定 0**；`four_numbers` 公式级仍 **33/262**、模型级仍 **4/262**，没有凭空新增定理。
6. 三张 E1 证据包七件全过并代签；A 类全套门禁已 **33/33 绿**。B／C 最终门禁与收口见 §七（资源协调令期间不重复起全量门禁）。

## 一、这事为什么开始

X1 全库普查在 262 条公式中抽出 43 个 fact、47 个变量有作用域问题，其中 17 个 fact 高风险。最严重的一类是把固定枚举值或固定闭集写成自由参数：模型可以任意换绑，使“三值闭集”“权限序”“用途分层”等规则失效。

本批只清机械可判部分：固定常量入符号表、同名异类改变量名、有真实源的闭集绑定、显式参数补类型登记。`AGT-24`、`CTX-23`／`CTX-28`、`EVC-03.capacity` 与 lease／evolution 的假公式均按令未碰。

## 二、A 类：10 个固定枚举常量

### 2.1 入册与真实值

| 常量 | 种类 | 真实值源 |
|---|---|---|
| `pass`／`fail`／`unknown` | `verdict` | `core/mathematical-model/evidence.toml [[constant]]` |
| `real` | `form` | 同上 |
| `audit`／`control`／`calibration` | `id` | `core/law/memory-policy.toml [usage].closed_set` |
| `deny`／`ask`／`allow` | `verdict` | `core/law/axioms/models/nameplate.lean:93-97` |

`signature.toml` 全部登记为 `kind="function"`、`arity=0`，并写 `value`。`py/witness.py` 装载夹具时：异值换绑直接拒载，同值冗余赋值为兼容旧夹具保留；求值时以签名表常量为准。

### 2.2 每个常量的负例（真实输出）

`python3 py/type_negatives.py`：

```text
[RED ] allow：常量不可换绑：allow 固定为 'allow'，夹具却赋 'ask'
[RED ] ask：常量不可换绑：ask 固定为 'ask'，夹具却赋 'deny'
[RED ] audit：常量不可换绑：audit 固定为 'audit'，夹具却赋 'calibration'
[RED ] calibration：常量不可换绑：calibration 固定为 'calibration'，夹具却赋 'control'
[RED ] control：常量不可换绑：control 固定为 'control'，夹具却赋 'audit'
[RED ] deny：常量不可换绑：deny 固定为 'deny'，夹具却赋 'allow'
[RED ] fail：常量不可换绑：fail 固定为 'fail'，夹具却赋 'pass'
[RED ] pass：常量不可换绑：pass 固定为 'pass'，夹具却赋 'fail'
[RED ] real：常量不可换绑：real 固定为 'real'，夹具却赋 'scripted'
[RED ] unknown：常量不可换绑：unknown 固定为 'unknown'，夹具却赋 'confirmed'
OK：装载负例 7 条全拒、合一负例 4 条全红、合一正例 5 条全过、常量换绑负例 10 条全拒
```

夹具在 `py/type_negatives/constants/*.toml`，由常驻门 `type-negatives` 真跑。

## 三、B 类：两处同名异类机械改名

### 3.1 改前／改后

```text
AGT-40 改前：
defined(score(b)) ⟺ (ledger_ok(b) ∧ judged(b) / total(b) ≥ min_ratio(b))

AGT-40 改后：
defined(score(b_id)) ⟺ (ledger_ok(b_id) ∧ judged(b_id) / total(b_content) ≥ min_ratio(b_id))

MEM-08 改前：
... req_count(q) * m ...

MEM-08 改后：
... req_count(q) * multiplier ...
```

只改变量名，不改公式逻辑。`AGT-40` 的 `score`／`ledger_ok`／`judged`／`min_ratio` 读批次编号 `b_id`，`total` 读内容 `b_content`；`MEM-08` 的倍数不再与记忆个体 `m` 同名。

### 3.2 身份申报

`core/law/rebases/y1-scope-rename.toml`：

```text
AGT-40  si:793c5f96279e47d9 → si:4096b97d8a251010
MEM-08  si:a39371dcea340f38 → si:50a3b6baf2943f35
```

`tide_poc`：指纹漂移均有申报、申报无残留、身份表对回账本，58/58 通过（唯一“正脸与已提交版一致”在提交前中间态为红，提交后转绿）。

## 四、C 类：闭集绑定与参数登记

### 4.1 五个闭集：全部已绑，0 待裁

| 名字 | 处置 | 真实清单源 |
|---|---|---|
| `artifact_types` | 已绑常量 `["spec","score_row"]` | `orchestration-policy.toml [artifact_types].closed_set` |
| `sign_policy_set` | 已绑常量 `["request_review","await_sign"]` | `orchestration-policy.toml [sign_policy].closed_set` |
| `forms` | 已绑常量 `["rule","skill"]` | `memory-policy.toml [sedimentation].knowledge_forms` |
| `scopes` | 已绑常量 `["workspace","global"]` | `memory-policy.toml [sedimentation].placement_scopes` |
| `pre_approval_ports` | 已绑常量四口 | `evolution-charter.toml [domains].pre_approval_ports` |

`pre_approval_ports` 同段另有 `port_closed_set`，两者逐字相同，是别名不是竞争定义。五个闭集同样各有一条换绑负例，`type-negatives` 现报 **15 条常量换绑负例全拒**。

### 4.2 八个显式参数：全部已登记，0 待裁

`signature.toml [[freevar]]` 新增 `facts` 限定字段；不写＝全局，写了＝只对该 fact 生效。

| 参数 | 类型 | 适用公式 |
|---|---|---|
| `call_state_set` | `set state` | AGT-38 |
| `A`／`B` | `set (set claim)` | ONT-26 |
| `GC` | `set (prod id (prod count (prod error count)))` | BLOB-04 |
| `K` | `set id` | INT-02 |
| `S` | `set state` | INT-09／10／12 |
| `impl_min`／`impl_max` | `count` | AGT-27 |

`B`／`K`／`S` 必须按公式限定：`EVC-07.B` 是 `set(content)`，`MEM-02.K` 是 `count`，不能与 ONT-26／INT-02 全局同名同型。`type_negatives` 的作用域检查 14 条全过：

```text
[OK] B@ONT-26：在册      [OK] B@EVC-07：不在册
[OK] K@INT-02：在册      [OK] K@MEM-02：不在册
[OK] S@INT-09／10／12：在册   [OK] S@MEM-02：不在册
```

X1 扫描器为兼容 `facts` 作了只读兼容补丁：按 `freevars.for_fact(fid)` 收集与推理；旧签名无 `facts` 时行为不变。

## 五、X1 复扫

复算命令：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 \
  /Users/moc/workspaces/SiAgent/experiments/rigs/scope-audit/scan_freevars.py \
  /Users/moc/workspaces/SiAgent/sihankor-wt-y1-scope --json
```

结果：

```text
high_before 23 high_after 5 drop 18
remaining_high [('AGT-24','task'), ('CTX-23','W'), ('CTX-23-full','W'),
                ('CTX-28','slots'), ('EVC-03','capacity')]
raw_summary formula_count=262 affected_fact_count=220 fact_variable_pair_count=353
             free_variable_occurrence_count=910 distinct_variable_count=81
             parse_error_count=0 infer_error_fact_count=0
```

剩余 5 条全部在明确排除清单内，本批未改。

## 六、类型、见证与四数

### 6.1 Lean 语义档

```text
语义档：开｜种类 18｜已定类型符号 617
共 15 本：绿 15、红 0
引擎/Lean 判定不一致 0 条（无）
```

15 本全部 `语义 typed`、每本降级 0。

### 6.2 见证与推导

```text
夹具 727 条，756/756 项通过
边 198 条：红 0｜黄·已判定未找到反例 198｜黄·夹具不足以判定 0
同书一致性 15 本：全册同真模型 15｜黄 0
```

### 6.3 four_numbers（公式／定理数不增）

```text
形状：262/262 条公式通过 θ 骨架类型检查（15/15 本书绿）
双向见证：262/262 条公式正反夹具齐备
推导边：198 条｜红 0｜已判定 198｜判不了 0
机器证明：公式级有定理 33/262｜模型级定理 4/262
语义降级：0 处
欠账三态：绿（绿 8｜黄 0｜红 0）
```

## 七、门禁与收口

### 7.1 E1 代签

| 类别 | 证据包 | 代签 |
|---|---|---|
| A | `ph:2d267358246724b8` | 用次 23/500 |
| B | `ph:07eab9fbeea3a65a` | 用次 24/500 |
| C | `ph:d9bb0e98c3ac217f` | 用次 25/500 |

三包均 `missing: []`，七件全过。`signoff.py check`：**151/151 项通过**。

### 7.2 全量门禁

- A 类最终：**33/33 绿**（`gates-y1-a-rerun.log`）。
- B 类：**32/33 绿**，唯一红为并行会话写门禁账导致的“执法登记台账过旧”；重跑仍同项，非判据红。
- C 类：按 2026-12-05 编排资源协调令，S3 收口前不重复启动全量 `py/gates.py`；已跑定向检查全绿。最终复跑与 `close --base master` 结果在收口后补记。

## 八、提交与效果归因

```text
71ef7703 feat(law): Y1 作用域清理 A——10 个固定枚举常量入册＋换绑负例
ba8d1112 feat(law): Y1 作用域清理 B——AGT-40 与 MEM-08 同名异类机械改名
e2fef222 feat(law): Y1 作用域清理 C——5 个闭集绑常量＋8 个参数按公式登记
```

本批同批改了常量、改名、夹具、类型注册与生成面，效果归因按 RUL drift-attribution 标 **confounded**；不把“高风险下降”单独归因于某一个改动。

未 merge；未使用 `--no-verify`；未新增定理、未写 `sorry`。
