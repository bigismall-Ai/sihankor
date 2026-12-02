# P5-E 拆名二批施工报告（worktree：sihankor-wt-p5e-split2／分支：law/p5e-split-2／基底：master）

## 〇、结论先行（给不看细节的人）

1. **九条全拆，一条不剩**：未消歧台账 `core/law/undeclared-symbols.toml` 的 9 条
   （`effect`／`cycle`／`edge.all`／`declared`／`state`／`reject`／`x`／`L`／`expired`）
   全部拆开或消解，台账现在**零条**。
2. **三道验收全绿**：推导边 **195 条、红 0、判不了 0**；见证 **696 例、725/725 全绿**；
   语义档 **14 本全绿、降级 63 → 62（未上升）**。
3. **代签已落账**：证据包七件全过（`ph:a54fc1d8d7df4f5f`），代签授权 `m:b52f906d5e9018e0`，
   代签者 `d`，用次 2/500；`signoff.py check` 136/136 绿。
4. **门禁 26/28 绿**：红的两道＝**聊天口**（模型资产不在本机，基线就红）、
   **执法登记**（台账行锚在上一提交，随下一趟门自愈；基线也红）。与基线红名单一致，不劣化。
5. **一处需要人看**：`effect`／`cycle` 的执法代码仍停在旧读法（`decision_registry.py` 按集合用
   `effect`、`policy.py` 查计划用 `cycle`）——本批按任务书**不许改代码**，已在 §三 点名。

---

## 一、九条怎么拆的（逐条对表）

判据：台账已给依据的照依据；代码两处不一致的（`effect`／`cycle`）按「公式上下文更明确的一侧」
保留原名、另一侧另起新名；多读皆通的按论域分名。**不改代码，只改名字。**

| # | 符号 | 保留原名（读法／公式） | 新名（读法／公式） | 依据 |
|---|---|---|---|---|
| 1 | `effect` | `effect`＝布尔「有副作用」（AGT-10、ONT-08、ONT-12） | `effects`＝效果集（AGT-42、AGT-44） | ONT-12 是左式定义（`effect(i) ⟺ In(i)=nil`），且 `⊆` 只在集合侧成立——公式上下文更明确的一侧是布尔 |
| 2 | `cycle` | `cycle`＝依赖图成环（GRA-06 定义、GRA-07/08） | `plan_cyclic`＝计划成环（GRA-04） | GRA-06 是定义式（`∃ 边＋回得来`）——图侧更明确；计划侧只有一处用法 |
| 3 | `edge.all` | `edge.all`＝图的全部边（TID-11、THM-01） | `step.all`＝计划的全部步（ONT-11） | ONT-11 吃 `plan.of(c)`，物理上是「步」不是「边」 |
| 4 | `declared` | `declared`＝数据件里声明的值／集合／种类／形态／铭牌字段（AGT-04/15、CTX-13/14/15/22、MEM-10） | `registered`＝名册／册页在册的件（AGT-01 章程、AGT-02 工具、ONT-25 组件） | 把「喂什么」的差异归并成两类：声明值 vs 名册在册；ONT-25 的 gloss 本来就说「住册」 |
| 5 | `state` | `state`＝断言宿主态（`claim -> state`，EVI-03） | `object_state`＝运行件态（AGT-21/22/25、LSE-01/02/03/04/05/14、THM-02） | 签名面早把 `state` 的类型钉成 `claim -> state`（P2），保留它；代理／租约／潮汐都是运行件 |
| 6 | `reject` | `reject`＝写拒（BLOB-03） | `tide_reject`＝潮退／计划被拒（GRA-04、GRA-12） | 台账写明「写拒（BLOB-03，P2 定为 state）」——保留已声明类型的一侧；GRA-12 另立左式定义 |
| 7 | `L` | `L`＝账本集合（AGT/CTX/INT/ONT/GRA/TID/AUD 各条） | `anc`＝锚个体（ANC-04/05/06） | P5-D2 的权宜「把锚包进一元列表」随之解除：锚册现在直接给标量 |
| 8 | `x` | `x`＝交易／审计／潮汐主体（TID/AUD 各条） | `z`＝候选料（候选锚 ANC-01/09、证据 EVI-01、断言宿主 EVI-03、工具输出 CTX-09） | 台账列的 12 条逐条施工；「候选料」与「交易」两类论域分开，避开已占用的变量名 `c`／`e` |
| 9 | `expired` | `is_expired`（claim，布尔） | `expired_set`（claim -> set claim，集合） | 已在前批拆名、两名各有类型；符号 `expired` 已不在任何公式出现——**无残留，台账条目直接消** |

新增签名行 6 行：`effects`／`plan_cyclic`／`step.all`／`registered`／`object_state`／`tide_reject`；
新增词条 7 条（含 `anchor-individual`）。旧行 `reject`／`state` 的 note 与 `defined_in` 按拆后事实订正。

### 关于「代码侧仍需对齐」（点名，不代改）

- `effect`：`runtime/sihruntime/gateway.py:288` 按布尔用、`py/decision_registry.py:65-66` 按集合用。
  本批保留 `effect` 给布尔侧，集合侧公式改名 `effects`；**代码两处仍未统一**，下一线要么把
  `decision_registry` 的集合读法改名，要么把它并入 `effects`。
- `cycle`：`runtime/sihruntime/policy.py:666` 查计划、`runtime/sihruntime/domainpacks.py:1068` 查图。
  本批保留 `cycle` 给图侧，计划侧公式改名 `plan_cyclic`；**代码侧 plan 检查仍叫 cycle**，待对齐。

---

## 二、`session-convergence.toml`（P4-B 独占）核对

本批九个目标符号**一个都没出现在** `core/mathematical-model/session-convergence.toml`
（该册六条 CONV 公式只碰 `Tests`／`F`／`progress`／`stalling`／`destructive`／`W_min`／`p90`）。
因此：

- 该件**零改动**（`git diff master...HEAD -- .../session-convergence.toml` 为空）；
- 不存在「留在 CONV 册、留给 P4-B」的符号，也不影响本批三道验收（CONV 边 4 条照旧全判定）。

---

## 三、改到的文件

- `core/mathematical-model/`：agent-runtime（AGT-01/02/04/21/22/25/42/44）、
  anchor-algebra（ANC-01/04/05/06/09）、context（CTX-09）、evidence（EVI-01/03）、
  layer-boundary（ONT-11/25）、lease（LSE-01/02/03/04/05/14）、tide-transaction（GRA-04/12、THM-02）。
- `core/law/signature.toml`：6 行新增＋`reject`／`state`／`declared`／`effect`／`cycle`／`edge.all`／`L` 注记订正。
- `core/law/terms.toml`：7 条新词条。
- `core/law/rebases/p5e-split2.toml`：**49 条**旧→新逐条申报（27 条直接改名＋22 条上游身份波及）。
- `core/law/undeclared-symbols.toml`：九条全删，头部留处置表；现零条。
- `py/witness/`（夹具，允许改）：16 个单条夹具＋9 本整册模型的解释表／赋值随名改；
  anchor-algebra 整册模型把 `L` 的一元列表权宜改回标量 `anc`；memory／lease 整册模型补 `anc` 赋值。
- 生成面随工具重渲（**零手写**）：`generated/model/`（identities／model-index／symbols／
  kernel-vectors／rust-identities／enforcement-candidates）、`generated/lean/`、
  `generated/view/index.html`、`generated/selftest/`、`docs/HANDBOOK.md`。
- 越出任务书清单的一处（必须点名）：`runtime/tests/test_math_governance_b88.py` 的
  `agent-runtime.toml` 前缀 sha256 钉值随改名更新（该题的制度就是「旧公式逐字节钉死，
  改写须对表」；P5-B 同款先例）。只改钉值，不改判据。

---

## 四、三道验收（收尾现算）

| 门 | 命令 | 收尾读数 | 判 |
|---|---|---|---|
| 推导边 | `env PYTHONPATH=py python3 py/derive_check.py` | 边 **195**｜**红 0**｜已判定 195｜**判不了 0**；同书一致性 14 本全真 | 绿 |
| 见证 | `env PYTHONPATH=py python3 py/witness.py` | 夹具 **696** 条｜**725/725** 通过 | 绿 |
| 语义档 | `env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 py/lean_sketch.py --all --semantic` | 14 本绿、红 0｜**degraded 62**（基线 63，降 1）｜typed 6 本／typed_symbols 167 | 绿 |

拆名过程中 witness 红过两处，均按「改夹具不改判据」处置：lease 整册模型 `state` 行漏改
（补成 `object_state`）、memory 整册模型缺 `anc` 赋值（补 `anc = 800`，沿用原 `L` 取值）。
`anchor-algebra` 语义档由「fallback 0 降级」变「legacy 0 降级」——该册已不含已定类型符号，
旧译法无降级，总降级数因此 63→62。

---

## 五、签核（内容类 E1，代签）

- 证据包：builder 现算七件（见证双向／推导反例／语义档／身份波／语义差／期望假／潮汐闭合），
  **七件全过、missing 空**；包文件 `generated/model/signoff-evidence-packets/p5e-split2.json`，
  包哈希 `ph:a54fc1d8d7df4f5f`。
- 签名命令（原样）：

  ```
  env PYTHONPATH=py python3 py/signoff.py sign ph:a54fc1d8d7df4f5f \
    --delegate m:b52f906d5e9018e0 --actor d \
    --reason "P5-E 拆名二批：9 条；derive 195 边红0／witness 696 绿／语义档 14 本绿、降级不升"
  ```

  落账：`delegated_signed`（tier E1，`status=evidenced`，用次 2/500）。
- `env PYTHONPATH=py python3 py/signoff.py check` → **136/136 项通过**，台账零红。

---

## 六、门禁对照（`py/gates.py` 在最终 HEAD 上跑一次，原样贴）

```
28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["聊天口", "执法登记"]}}
```

| 红门 | 基线 | 本批 | 说明 |
|---|---|---|---|
| 聊天口 | 红 | 红 | `tower_onnx` 模型件不在本机（环境红，与法源无关） |
| 执法登记 | 红 | 红 | 门禁台账最新行锚在上一提交（`d57bb96b`）≠ 当前 HEAD——这是「台账行不随施工提交」的既有口径，下一趟门自愈；close 的第二趟已只剩「聊天口」一道 |

首趟门在提交前跑过（6 红，含视图／内核对表／自报／真机运行时／提交门／自检）；四道生成面／
夹具面已逐个复绿（视图重渲、kernel 重产、AGENTS 重渲 diff 空、runtime 钉值对表、正脸随提交对表），
**没有为跑门而重复跑全量门**。

---

## 七、收口闸 close（原样贴）

命令：`env PYTHONPATH=py python3 py/taskbook.py close --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p5e-split2 --branch law/p5e-split-2 --base master`

```
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-p5e-split2（分支 law/p5e-split-2／基线 master）
基线红名单来源：台账最近一行（commit=d57bb96b）（2 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——3 笔提交；考题件：runtime/tests/test_math_governance_b88.py
  ✓ 考题实跑绿（对新考题件跑 discover）——考题实跑绿：test_math_governance_b88:绿
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 1 道：聊天口；基线来源：台账最近一行（commit=d57bb96b））
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「chore」＋批号描述在位＋主题行合固定模板
── 合计：0/5 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "ok", "detail": {"failed": 0,
 "baseline": ["聊天口", "执法登记"], "baseline_source": "台账最近一行（commit=d57bb96b）"}}
```

口径说明：close 自己跑两趟 gates。第一趟把门禁台账行锚到当前 HEAD 后，「执法登记」在趟间
自然转绿——所以第二趟只剩「聊天口」一道（基线 2 道），不劣化。台账行不入施工提交（照 P5-A／
P5-D2 先例）。本报告最后一笔是纯文档提交（close 之后补读数），不碰判据与生成面。

## 八、提交清单

```
11bc0e0 feat: P5-E 拆名二批——9 条全拆（模型／签名／词册／见证夹具／身份申报）
c62a2f5 docs: P5-E 拆名二批施工报告（九条全拆／三道验收／签核／门禁对照）
12522e2 chore: P5-E 补笔——AGENTS 重渲（根文件表纳入本批报告）
```

## 九、给下一线的三件事

1. `effect`／`cycle` 的代码侧仍停在旧读法（见 §一末）；要不要改代码、改哪一侧，等人裁。
2. `x` 台账只列了 12 条公式；ANC-02（`anchor.link(e,x,y)`）等未列入的 `x` 本批未动——
   那些是链路端点变量，不属于本条「四种角色」清单。
3. `declared` 的「声明值」与「名册在册」两类已分名，但**没有代码调用点**可反查口径；
   将来若登记面要按这两类分别执法，得先给运行时补调用点。
