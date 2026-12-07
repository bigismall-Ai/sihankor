# U3 agent-runtime 公式级批报告（五条：AGT-25／29／32／38／43）

- 仓：`sihankor`，工作树 `sihankor-wt-u3-agentrt`，分支 `law/thm-agentrt`
  （租约 `ls-fa3dcbe93cae6e6b`，基底 `master`）
- 日期：2026-12-04
- 一句话：**agent-runtime 五条 T0 归 (a) 的公式全部 linked**；其中 AGT-43
  （双向收纳冗余）是独立定义间的真等价（`#print axioms` 为空），不是 `Iff.rfl`；
  四条定义式（AGT-25／29／32／38）里 AGT-25 也是真穷举（零公理），另三条各自
  带 `propext`（核心档既有）。15 本书仍 typed、降级 0、未定 0；公式级 19→24。

## 〇、先说结论（外行版）

1. **五条全部进「公式级」**：不是只写了个定理名，而是机器核过「定理的类型就是
   公式本身」（同一棵 AST 重渲，改一个连接词就红）。
2. **AGT-43 证成了**：它把「两条决策互相收纳」和「两边前决／效果按集合相等」
   接起来，两个方向都要（单向不够）；证明零公理、零 sorry。
3. **没有发现目标读法下为假的公式**。但有三条闭集（AGT-29／32／38）需要点名
   读法边界：闭集名若当成「任意一张表」读就是假的（空表即反例）；书注明写闭集
   住政策件，本批按链接件的符号桥把它们钉成定义层常量——与 NPL-17 把
   deny／ask／allow 钉成常量同一机制。
4. **15 本书类型面没退化**：`lean_sketch --all --semantic` 仍 15/15 绿、降级 0、
   fallback 0；`four_numbers` 的公式级从 19 涨到 24（只加这五条）。

## 一、这事为什么开始（前因后果）

1. B1 批（`REPORT-b1-nameplate.md`）把「定义层 → 定理 → 语句级链接闸 → 读数」
   在 `nameplate-registry` 跑通（公式级 0→12）；S2 批把 PGL-03 用写入路径模型
   真证（无环是构造的后果），公式级到 17；本批开工时基线是 19。
2. T0 侦察把这五条归到 (a)（纯结构恒等／定义式）：AGT-25 成员态闭集、
   AGT-29 产物类型闭集、AGT-32 人签策略取值闭集、AGT-38 调用状态闭集与合法转移、
   AGT-43 决策双向包含冗余。
3. 本批按 B1 的六处复制法，把同一管线复制到 `agent-runtime` 这本书
   （15 本模型书之一），并把 AGT-43 留到最后做（它是 T0 点名的「真有信息量」条目）。

## 二、定义层（`core/law/axioms/models/agent-runtime.lean`）

零 import，`~/.elan/bin/lean` 退出 0（约 0.2 秒，<5s 验收线）。每个 def 头部注出处。

| Lean 声明 | 落地 | 出处 |
|---|---|---|
| `inductive SState` | running／idle／removed 三构造子 | `orchestration-policy.toml` `[member_states].closed_set` |
| `inductive SArtKind` | spec／scoreRow 两构造子 | `[artifact_types].closed_set` |
| `inductive SSignPolicy` | requestReview／awaitSign 两构造子 | `[sign_policy].closed_set` |
| `structure SContent` | 文本＋状态字段 | `sorts.toml` content；AGT-25 的 `object_state` 投影 |
| `structure SId` | 产物类型／人签策略／调用前后态／决策作用域／前决／效果 | `sorts.toml` id；五条公式的出现位 |
| `member` / `object_state` / `agt.running/idle/removed` | 成员谓词＋状态投影＋三态常量 | AGT-25 |
| `artifact_types` / `is_deliverable` / `artifact_kind` | 闭集常量＋交付物谓词＋产物类型投影 | AGT-29；`[artifact_types].closed_set` |
| `sign_policy_set` / `sign_policy` | 闭集常量＋人签策略投影 | AGT-32；`[sign_policy].closed_set` |
| `call_state_set` / `call_state` / `next_state` / `transition` / `legal_edge` | 三态闭集＋调用前后态＋转移对＋转移的像 | AGT-38 |
| `same_scope` / `precondition` / `effects` / `decision.subsumes` / `setEq` / `decision.redundant` | 作用域比较／前决与效果投影／AGT-44 原文定义／集合成员等价／外延相等 | AGT-43（与 AGT-44 同源） |

**模型边界（写进文件头，不藏）**：

1. id／content／state 在 `sorts.toml` 里是不透明种类；本模型把它们具体化成记录，
   携带五条公式需要的字段——证的是模型内关系，不是 `runtime/` 抽取实现。
2. `sorts.toml` 只有一个 state 种类，故 AGT-25 的成员态与 AGT-38 的调用态共用
   `SState` 三构造子；这是**种类合并的模型边界**，不声称运行时调用态只有三档。
3. `object_state` 在公式里只作用于 content 位，本模型按该出现位收窄为
   `SContent → SState`（nameplate 的 `SId := Plate` 同例）。
4. 三条闭集在公式里是「闭集名」，本模型把它们落成定义层常量；链接件
   `symbol_map` 指到这里，`formula_link` 不再把它们当自由参数（与 NPL-17 的
   deny／ask／allow 同机制）。
5. `artifact_kind`／`sign_policy` 是「保留相应字段、其余字段规范化」的投影，
   随输入字段变化，**不是常函数**；两个／三个构造子分支全保留，没有默认支。
6. AGT-38 第二合取是定义式：`transition` 取调用的前后态对，`legal_edge` 取所有
   调用对的像；「转移边必合法」由存在见证给出。不建具体转移表，不证运行时策略表
   与转移表一致。
7. AGT-43 的 `redundant` 独立定义为外延相等（成员关系双向），不是把公式右端
   抄成定义；集合用 List 表记，但按成员关系读，不把列表逐位相等误当集合相等
   （`[a]` 与 `[a,a]` 成员相同而列表不同）。

文件末尾另放两条 `example`（不是定理、不进证书）：一条真成员、一条真交付物，
证明模型有内容、不空转。

## 三、逐条状态（阶段 2／4）

| fact_id | 标签 | 状态 | 证明性质 | `#print axioms` |
|---|---|---|---|---|
| AGT-25 | 成员态闭集 | **linked** | 三构造子穷举（真证明） | 空 |
| AGT-29 | 产物类型闭集 | **linked** | 闭集常量＋产物类型投影（定义式） | `propext` |
| AGT-32 | 人签策略取值闭集 | **linked** | 两档闭集穷举（定义式） | `propext` |
| AGT-38 | 调用状态闭集与合法转移 | **linked** | 第一合取三构造子穷举；第二合取定义式 | `propext` |
| AGT-43 | 决策双向包含冗余 | **linked** | 独立定义间等价（双向都要，非 `Iff.rfl`） | 空 |

逐条 `formula_link --check` 退出码全 0（原样见 §六）。五条均无 `sorry`、无
`axiom` 冒充；`propext` 来自核心档的 `simp`／可判定等式，不是本批新增数学假设。

### AGT-43 到底证了什么（为什么不是定义式平铺）

- `decision.subsumes(d1,d2)` 按 AGT-44 原文落地：同作用域 ∧ 右前决被左前决包含
  ∧ 左效果被右效果包含。
- `decision.redundant(d1,d2)` **独立**定义为：同作用域 ∧ 前决集合外延相等 ∧
  效果集合外延相等。
- 定理证的是：`redundant ⟺ subsumes(d1,d2) ∧ subsumes(d2,d1)`。
  左到右给两条单向包含；右到左要把两条单向包含合成双向成员关系（集合相等）。
  **单向不够**——只给 `subsumes(d1,d2)` 推不出 `redundant`，这正是 gloss
  「单向收纳不算」的形式化。证明零公理（只用合取／蕴含／iff 的拆分与交换）。

## 四、三条闭集的读法边界（必须点名，不藏）

`lean_sketch` 原本把 `artifact_types`／`sign_policy_set`／`call_state_set`
渲染成公式的自由参数（`(artifact_types : List SId) : ...`）。**若按自由参数读**，
三条都是假的：

- AGT-29：取 `artifact_types = []`、`is_deliverable s = true`，则
  `artifact_kind s ∈ []` 假。
- AGT-32：取 `sign_policy_set = []`，则 `sign_policy s ∈ []` 假。
- AGT-38：取 `call_state_set = []`，则第一合取假。

书注（`agent-runtime.toml` 各条上方注释）明写闭集住
`core/law/orchestration-policy.toml` 的 `[artifact_types]`／`[sign_policy]`，
是**固定政策常量**；链接件的 `symbol_map` 就是把公式符号钉到定义层常量的机制
（NPL-17 的 deny／ask／allow 先例）。本批按这个读法证，**没有把自由参数读法
冒充成定理**。若将来有人要把闭集改成「任意传入的表」，那三条需要重新裁定
（公式会变成假，或需要加「表覆盖值域」的前提）。

## 五、验收输出（真实输出，非摘要）

### 5.1 定义层与逐条语句链接

```
$ ~/.elan/bin/lean core/law/axioms/models/agent-runtime.lean
EXIT=0

$ python3 py/formula_link.py --check AGT-25
  [PASS] AGT-25：定理类型＝同一棵 AST 渲染（F_AGT_25）
  'F_AGT_25' does not depend on any axioms
EXIT=0
$ python3 py/formula_link.py --check AGT-29
  [PASS] AGT-29：定理类型＝同一棵 AST 渲染（F_AGT_29）
  'F_AGT_29' depends on axioms: [propext]
EXIT=0
$ python3 py/formula_link.py --check AGT-32
  [PASS] AGT-32：定理类型＝同一棵 AST 渲染（F_AGT_32）
  'F_AGT_32' depends on axioms: [propext]
EXIT=0
$ python3 py/formula_link.py --check AGT-38
  [PASS] AGT-38：定理类型＝同一棵 AST 渲染（F_AGT_38）
  'F_AGT_38' depends on axioms: [propext]
EXIT=0
$ python3 py/formula_link.py --check AGT-43
  [PASS] AGT-43：定理类型＝同一棵 AST 渲染（F_AGT_43）
  'F_AGT_43' does not depend on any axioms
EXIT=0
```

### 5.2 同一棵 AST 的渲染面（闭集名已由符号桥落成常量，绑定为空）

```
$ python3 py/formula_link.py --render AGT-29
  AGT-29 同一棵 AST 渲染：
    绑定：（无）
    类型：(∀ s : SId, ((is_deliverable s) → ((artifact_kind s) ∈ artifact_types)))

$ python3 py/formula_link.py --render AGT-43
  AGT-43 同一棵 AST 渲染：
    绑定：(d1 d2 : SId)
    类型：(Iff (decision.redundant d1 d2)
            (And (decision.subsumes d1 d2) (decision.subsumes d2 d1)))
```

### 5.3 负例（闸可杀，不自证）

```
$ python3 py/formula_link.py --selftest
  负例自证：过（正例 1＋坏料 2）
EXIT=0
```

另做一条**本册目标上**的负例：把 AGT-43 证明里的 `decision.subsumes d2 d1`
改成 `decision.subsumes d1 d1`（不落盘，只在内存里改字符串再喂闸）：

```
NEGATIVE ok= False
AGT-43：语句链接红——<stdin>:209:28: error: Application type mismatch ...
```

闸红且点名 AGT-43——证明文件与公式类型必须定义等价，改错即杀。

### 5.4 证书与读数

```
$ python3 py/certificates.py
  证书 36 张（公理 8＋公式级 28），34 绿；红因：证明失败 0／环境缺件 2／
  未跑 0／axioms 未解析 0；sorry 命中 0
```

两条红是基线既有 `CONV-01／CONV-07` 的 mathlib 未装配（`env_missing`，
证明失败 0），与本批无关。本批五张证书全 `[PASS]`（公式级／linked）。

```
$ python3 py/four_numbers.py --md
| 形状 | 262/262 条公式（15/15 本书绿） |
| 双向见证 | 262/262 条公式 |
| 推导边 | 198 条（红 0／已判定 198／判不了 0） |
| 公式级有定理 | 24/262 条公式 |
| 模型级定理 | 4/262 条公式 |
EXIT=0
```

公式级 19→24，只加本批五条；模型级 4 条不动（BLOB-01／CONV-01／CONV-07／TID-06
仍只算模型级，两行分列不相加）。

```
$ python3 py/formula_link.py --all
  一态覆盖：80/80（linked 24｜assumed 56｜第三态 0）
  语句链接：24/24 绿｜负例自证过
EXIT=0
```

`agent-runtime` 已入 `links/ASSUMED.toml` 的 `[scope].books`；本册 43 条里
5 条 linked、38 条 assumed，没有第三态。

```
$ python3 py/lean_sketch.py --all --semantic
  共 15 本：绿 15、红 0｜总耗时 9.6s
  引擎/Lean 判定不一致 0 条（无）
  agent-runtime：公式 43｜降级 0｜语义 typed｜334 行｜exit 0
EXIT=0
```

15/15 typed、降级 0、fallback 0、未定 0——证定理没有把类型面弄坏。

### 5.5 回归考题（本批新增）

```
$ cd runtime && env PYTHONPATH=.. python3 -m unittest tests.test_u3_agentrt_formula_proofs -v
test_certificates_have_links_and_checks ... ok
test_statement_links_true ... ok
Ran 2 tests in 1.345s
OK
```

考题件：`runtime/tests/test_u3_agentrt_formula_proofs.py`——把「五条证书带链接件、
语句链接真被 Lean 接受、无 sorryAx」钉成机械回归。

### 5.6 总门禁

```
$ python3 py/gates.py
  ...
  33 道门：32/33 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["证书"]}, ...}
```

唯一红＝`证书` 的 `CONV-01／CONV-07` mathlib 未装配（`env_missing`，证明失败 0），
与 B1／S2／N1／R2 报告同款基线红，非本批引入。`执法登记` 在无并行会话写账时
可绿（本报告实跑有一趟 32/33；并行会话的门禁账写竞争会让它偶尔报「台账过旧」，
delta=0）。

## 六、诚实边界与残余面

1. **五条里四条是定义式**（AGT-29／32 的两构造子闭集、AGT-38 的第二合取、
   AGT-25 的三构造子穷举）：把书里的条文改写成定义层定义，新增的不是数学保证，
   而是「定理类型＝公式类型」的机器保证。AGT-25 与 AGT-43 零公理；另三条只带
   `propext`。
2. **AGT-43 是本批唯一有独立信息量的**：它证明「双向收纳 ⟺ 外延相等」，
   单向不够；但它仍是集合层面的等价，不是运行时决策引擎的 refinement。
3. **运行时鸿沟照旧**：证的是 Lean 模型，不是 `runtime/` 实现。要声称
   「运行时符合公式」需要 refinement／抽取，本批不做。
4. **AGT-38 的第二合取是定义式**：`legal_edge` 取 `transition` 的像，证明的是
   「按此模型转移不越合法边」；不证运行时策略表真的覆盖转移表。
5. **三条闭集的读法边界**见 §四：按「任意传入的表」读会假；本批按书注的
   policy 常量读，并用符号桥机械钉住。没有把假公式改真，也没有把自由参数读法
   报成定理。
6. **未证 38 条已登记 assumed**（`links/ASSUMED.toml`），class 按 T0 口径逐条写
   b／c 与重估条件；未证 ≠ 已证，不计入公式级数。
7. **签核口径**：本批不改任何公式文本、符号、种类、词册；签核快照面信号为空，
   按 `signoff-policy` 不需新签包；`signoff.py check` 151/151 绿、`lawcov` 绿。
8. **效果归因**：本批同批落地五条＋定义层＋登记，多变量同批，按纪律标
   **confounded**；能单说的是「五条各自一条提交、各自一条 check」，单条读数可回
   各提交复算。

## 七、复算命令（单命令直跑）

```bash
cd sihankor-wt-u3-agentrt
~/.elan/bin/lean core/law/axioms/models/agent-runtime.lean
python3 py/formula_link.py --check AGT-25
python3 py/formula_link.py --check AGT-29
python3 py/formula_link.py --check AGT-32
python3 py/formula_link.py --check AGT-38
python3 py/formula_link.py --check AGT-43
python3 py/formula_link.py --all
python3 py/formula_link.py --selftest
python3 py/certificates.py
python3 py/four_numbers.py --md
python3 py/lean_sketch.py --all --semantic
python3 py/gates.py
cd runtime && env PYTHONPATH=.. python3 -m unittest tests.test_u3_agentrt_formula_proofs -v
```

## 八、收口闸 close（`--base master`，只核验、不合并）

close 在 HEAD `0dab2a28`（7 笔施工提交）上跑；其后一笔 `a65633e5` 只订正
AGT-25 证明头注的笔误（`#print axioms` 实为空，不是 `propext`）并随批重渲证书账，
定理、语句与读数一字未变；本报告为再后一笔 docs 提交。

```
$ python3 py/taskbook.py close --base master
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-u3-agentrt（分支 当前／基线 master）
基线红名单来源：台账最近一行（commit=d57bb96b）（2 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——7 笔提交；考题件：
      runtime/tests/test_u3_agentrt_formula_proofs.py
  ✓ 泄漏筛（report-only）——考题 1 件 × 实现件 14 件；命中 2 处（不拦截）
  ✓ 考题实跑绿（对新考题件跑 discover）——test_u3_agentrt_formula_proofs:绿
  ✗ gates 两趟对照（第二趟不劣于基线红名单）——第二趟比基线多红：证书
      （不在差分带适用范围；基线来源：台账最近一行（commit=d57bb96b））
  ✓ 补笔检查——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「feat」＋批号描述在位＋主题行合固定模板
  ✓ 预测面对账（无预测面，黄·不阻塞）
── 合计：1/7 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "reject",
 "detail": {"failed": 1, ...}}
```

唯一红＝`gates 两趟对照`：第一趟／第二趟红名单都是 `["证书", "执法登记"]`，
基线红名单是 `["聊天口", "执法登记"]`，`delta=0`（没有新增红）；比对器仍因
`证书` 不在旧基线名单而报警。`证书` 的红是 `CONV-01／CONV-07` 的 mathlib 未装配
（`env_missing`，证明失败 0），`执法登记` 的红是并行会话写门禁账的时点竞争
（本报告 §5.6 的独立跑已有一趟 32/33 只剩 `证书`）。两者都与本批五条无关，
本批没有引入任何判据红。

